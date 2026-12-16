import re
import hashlib
import uuid
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.ai.extraction.engine import extract_order_from_transcript
from app.authentication.security import enforce_restaurant_scope, get_current_user, record_audit_log
from app.database.session import ensure_utc, get_db, iso_utc, utcnow
from app.models.entities import ExtractionReceipt
from app.models import (
    Conversation,
    ConversationMessage,
    Device,
    DeviceAssignment,
    DeviceEvent,
    ItemAvailability,
    KitchenTicket,
    MenuItem,
    Notification,
    Order,
    OrderDraft,
    OrderItem,
    OrderItemModifier,
    OrderStatusHistory,
    RestaurantSettings,
    RestaurantTable,
    ServiceSession,
    User,
)
from app.realtime.ws_manager import ws_manager
from app.schemas.common import (
    OrderConfirmRequest,
    OrderExtractRequest,
    OrderItemStatusUpdateRequest,
    OrderStatusUpdateRequest,
)
from app.services.order_billing import (
    EXCLUDED_ITEM_STATUSES,
    ITEM_STATUSES,
    TERMINAL_ITEM_STATUSES,
    VALID_ITEM_TRANSITIONS,
    VALID_ORDER_TRANSITIONS,
    compute_order_payload_hash,
    compute_order_subtotal_paise,
    is_item_billable,
    sync_session_bill_staleness,
)

router = APIRouter(prefix="/api", tags=["Orders & Kitchen Display"])

VALID_TRANSITIONS = VALID_ORDER_TRANSITIONS


def _serialize_order(o: Order, table_number: str = "?", waiter_name: str = "Waiter", ticket_number: Optional[str] = None) -> dict:
    billable_subtotal = compute_order_subtotal_paise(o)
    ready_count = sum(1 for it in o.items if it.prep_status == "READY")
    active_count = sum(1 for it in o.items if is_item_billable(it))
    unavailable_count = sum(1 for it in o.items if it.prep_status == "UNAVAILABLE")
    cancelled_count = sum(1 for it in o.items if it.prep_status == "CANCELLED")
    return {
        "id": o.id,
        "order_number": o.order_number,
        "ticket_number": ticket_number or f"KOT-{o.order_number}",
        "session_id": o.session_id,
        "table_id": o.table_id,
        "table_number": table_number,
        "waiter_id": o.waiter_id,
        "waiter_name": waiter_name,
        "round_number": o.round_number,
        "status": o.status,
        "priority": o.priority,
        "is_delayed": o.is_delayed,
        "special_instructions": o.special_instructions,
        "kitchen_notes": o.kitchen_notes,
        "subtotal_paise": billable_subtotal,
        "original_transcript": o.original_transcript,
        "was_corrected": o.was_corrected,
        "created_at": iso_utc(o.created_at),
        "accepted_at": iso_utc(o.accepted_at),
        "preparing_at": iso_utc(o.preparing_at),
        "ready_at": iso_utc(o.ready_at),
        "served_at": iso_utc(o.served_at),
        "ready_items_count": ready_count,
        "active_items_count": active_count,
        "unavailable_items_count": unavailable_count,
        "cancelled_items_count": cancelled_count,
        "items": [
            {
                "id": it.id,
                "menu_item_id": it.menu_item_id,
                "item_code": it.item_code,
                "item_name": it.item_name,
                "variant_name": it.variant_name,
                "quantity": it.quantity,
                "unit_price_paise": it.unit_price_paise,
                "line_total_paise": it.line_total_paise if is_item_billable(it) else 0,
                "original_line_total_paise": it.line_total_paise,
                "customizations": it.customizations,
                "notes": it.notes,
                "prep_status": it.prep_status,
                "is_billable": is_item_billable(it),
            }
            for it in o.items
        ],
    }


async def _load_enriched_orders(db: AsyncSession, restaurant_id: str, session_id: Optional[str] = None, statuses: Optional[list[str]] = None) -> list[dict]:
    stmt = (
        select(Order)
        .where(Order.restaurant_id == restaurant_id)
        .options(selectinload(Order.items))
        .order_by(Order.created_at.desc())
    )
    if session_id:
        stmt = stmt.where(Order.session_id == session_id)
    if statuses:
        stmt = stmt.where(Order.status.in_(statuses))
    orders = list((await db.execute(stmt)).scalars().all())
    if not orders:
        return []

    tables = list((await db.execute(select(RestaurantTable).where(RestaurantTable.restaurant_id == restaurant_id))).scalars().all())
    table_map = {t.id: t.table_number for t in tables}
    users = list((await db.execute(select(User).where(User.restaurant_id == restaurant_id))).scalars().all())
    user_map = {u.id: u.full_name for u in users}
    tickets = list((await db.execute(select(KitchenTicket).where(KitchenTicket.restaurant_id == restaurant_id))).scalars().all())
    ticket_map = {t.order_id: t.ticket_number for t in tickets}

    return [
        _serialize_order(
            o,
            table_map.get(o.table_id, "?"),
            user_map.get(o.waiter_id, "Waiter"),
            ticket_map.get(o.id),
        )
        for o in orders
    ]


@router.post("/orders/extract")
async def extract_order_draft(
    payload: OrderExtractRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    rest_id = enforce_restaurant_scope(current_user, None)
    sess = (
        await db.execute(
            select(ServiceSession).where(ServiceSession.id == payload.session_id, ServiceSession.restaurant_id == rest_id)
        )
    ).scalar_one_or_none()
    if not sess:
        raise HTTPException(status_code=404, detail="Service session not found")
    if payload.source in ("mic", "wearable", "voice", "wearable_mic", "browser_mic") and sess.consent_status != "GRANTED":
        raise HTTPException(
            status_code=403,
            detail=f"Voice extraction blocked: session recording consent is {sess.consent_status}. Grant consent or use manual entry.",
        )

    capture = None
    if payload.capture_id:
        capture = hashlib.sha256(f"{rest_id}:{sess.id}:{current_user.id}:{payload.capture_id}".encode()).hexdigest()
        receipt = await db.get(ExtractionReceipt, capture)
        if receipt:
            d = await db.get(OrderDraft, receipt.draft_id)
            if not d or d.status != "DRAFT":
                raise HTTPException(409, "This capture has already been processed.")
            return dict(draft_id=d.id,conversation_id=d.conversation_id,items=d.items_payload,
                original_transcript=d.original_transcript,translated_transcript=d.translated_transcript,
                intent=d.detected_intent,estimated_total_paise=d.estimated_total_paise,
                clarification_questions=d.clarification_questions,unavailable_items=d.unavailable_items,
                requires_clarification=d.requires_clarification,service_requests=[],replayed=True)
    existing_draft = None
    if payload.existing_draft_id:
        existing_draft = (
            await db.execute(
                select(OrderDraft).where(
                    OrderDraft.id == payload.existing_draft_id,
                    OrderDraft.session_id == sess.id,
                    OrderDraft.restaurant_id == rest_id,
                    OrderDraft.waiter_id == current_user.id,
                    OrderDraft.status == "DRAFT",
                )
            )
        ).scalar_one_or_none()
        if not existing_draft:
            raise HTTPException(status_code=404, detail="Active order draft not found for this session")

    prior = existing_draft.items_payload if existing_draft else None
    if payload.edited_items is not None:
        # Recreate client edits from authoritative menu rows, never client prices.
        ids = [i.menu_item_id for i in payload.edited_items]
        menu = (await db.execute(select(MenuItem).where(MenuItem.id.in_(ids),MenuItem.restaurant_id==rest_id))).scalars().all()
        by_id = {m.id:m for m in menu}
        prior = []
        for row in payload.edited_items:
            dish = by_id.get(row.menu_item_id)
            if not dish or not dish.available or not dish.is_active:
                raise HTTPException(409, "Menu changed. Review your existing draft.")
            prior.append(dict(**row.model_dump(),item_code=dish.item_code,item_name=dish.name,
                available=True,unit_price_paise=dish.price_paise,line_total_paise=dish.price_paise*row.quantity))
    try:
        res = await extract_order_from_transcript(
            db,
            restaurant_id=rest_id,
            transcript=payload.transcript,
            language=payload.language,
            existing_items=prior,
            outlet_id=sess.outlet_id,
        )
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    if payload.speaker == "waiter" and re.search(
        r"\b(?:do you want|would you like|shall i|did you say|is that (?:correct|all))\b|అంతే కదా|ఓకేనా|ठीक है ना",
        payload.transcript,
        re.I,
    ):
        res["intent"] = "ASK_CONFIRMATION"
        res["items"] = existing_draft.items_payload if existing_draft else []
        res["estimated_total_paise"] = sum(
            item["unit_price_paise"] * item["quantity"] for item in res["items"]
        )
        res["clarification_questions"] = ["Wait for customer confirmation before changing the order draft."]
        res["requires_clarification"] = True

    conv = Conversation(
        restaurant_id=rest_id,
        session_id=sess.id,
        mode="ORDER",
        detected_language=res["detected_language"],
        source=payload.source,
    )
    db.add(conv)
    await db.flush()
    db.add(
        ConversationMessage(
            conversation_id=conv.id,
            speaker=payload.speaker,
            language=res["detected_language"],
            original_text=payload.transcript,
            translated_text=res["translated_transcript"],
            target_language="en",
            intent=res["intent"],
            provider=res["provider"],
        )
    )

    if existing_draft:
        existing_draft.conversation_id = conv.id
        existing_draft.original_transcript = "\n".join(
            text for text in (existing_draft.original_transcript, payload.transcript) if text
        )
        existing_draft.translated_transcript = res["translated_transcript"]
        existing_draft.detected_intent = res["intent"]
        existing_draft.items_payload = res["items"]
        existing_draft.uncertain_fields = res["uncertain_fields"]
        existing_draft.clarification_questions = res["clarification_questions"]
        existing_draft.unavailable_items = res["unavailable_items"]
        existing_draft.requires_clarification = res["requires_clarification"]
        existing_draft.estimated_total_paise = res["estimated_total_paise"]
        draft = existing_draft
    else:
        draft = OrderDraft(
            restaurant_id=rest_id,
            session_id=sess.id,
            waiter_id=current_user.id,
            conversation_id=conv.id,
            original_transcript=payload.transcript,
            translated_transcript=res["translated_transcript"],
            detected_intent=res["intent"],
            items_payload=res["items"],
            uncertain_fields=res["uncertain_fields"],
            clarification_questions=res["clarification_questions"],
            unavailable_items=res["unavailable_items"],
            requires_clarification=res["requires_clarification"],
            estimated_total_paise=res["estimated_total_paise"],
            status="DRAFT",
        )
        db.add(draft)
    if capture:
        await db.flush()
        db.add(ExtractionReceipt(id=capture, draft_id=draft.id))
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        if capture and await db.get(ExtractionReceipt, capture):
            raise HTTPException(409, "Capture already processed. Refresh the current draft.")
        raise

    return {
        "draft_id": draft.id,
        "conversation_id": conv.id,
        **res,
    }


@router.get("/orders/drafts/{session_id}")
async def list_session_drafts(
    session_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    rest_id = enforce_restaurant_scope(current_user, None)
    drafts = list(
        (
            await db.execute(
                select(OrderDraft)
                .where(OrderDraft.session_id == session_id, OrderDraft.restaurant_id == rest_id)
                .order_by(OrderDraft.created_at.desc())
            )
        )
        .scalars()
        .all()
    )
    return [
        {
            "id": d.id,
            "intent": d.detected_intent,
            "original_transcript": d.original_transcript,
            "translated_transcript": d.translated_transcript,
            "items": d.items_payload,
            "clarification_questions": d.clarification_questions,
            "unavailable_items": d.unavailable_items,
            "requires_clarification": d.requires_clarification,
            "estimated_total_paise": d.estimated_total_paise,
            "status": d.status,
            "created_at": iso_utc(d.created_at),
        }
        for d in drafts
    ]


def _order_matches_payload(existing_order: Order, payload: OrderConfirmRequest, req_hash: str) -> bool:
    if existing_order.payload_hash:
        return existing_order.payload_hash == req_hash
    if existing_order.session_id != payload.session_id:
        return False
    existing_sig = [
        (it.menu_item_id, it.variant_name, it.quantity, sorted(it.customizations or []), (it.notes or "").strip())
        for it in existing_order.items
    ]
    incoming_sig = [
        (it.menu_item_id, it.variant_name, it.quantity, sorted(it.customizations or []), (it.notes or "").strip())
        for it in payload.items
    ]
    return existing_sig == incoming_sig


@router.post("/orders/confirm")
async def confirm_order(
    payload: OrderConfirmRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    rest_id = enforce_restaurant_scope(current_user, None)
    idem_key = (payload.idempotency_key or "").strip()
    if not idem_key:
        raise HTTPException(status_code=400, detail="idempotency_key is required")
    if not payload.items:
        raise HTTPException(status_code=400, detail="Order must contain at least one item")

    req_hash = compute_order_payload_hash(
        session_id=payload.session_id,
        items=[it.model_dump() for it in payload.items],
        special_instructions=payload.special_instructions,
        priority=payload.priority,
    )

    # Strict idempotency guard against double-clicks or network retries
    existing_order = (
        await db.execute(
            select(Order)
            .where(Order.idempotency_key == idem_key)
            .options(selectinload(Order.items))
        )
    ).scalar_one_or_none()
    if existing_order:
        if not _order_matches_payload(existing_order, payload, req_hash):
            raise HTTPException(
                status_code=409,
                detail="Conflicting order payload for an already-used idempotency key. Start a fresh submission.",
            )
        table = (await db.execute(select(RestaurantTable).where(RestaurantTable.id == existing_order.table_id))).scalar_one()
        waiter = (await db.execute(select(User).where(User.id == existing_order.waiter_id))).scalar_one_or_none()
        ticket = (await db.execute(select(KitchenTicket).where(KitchenTicket.order_id == existing_order.id))).scalar_one_or_none()
        return {
            "duplicate_prevented": True,
            "order": _serialize_order(
                existing_order,
                table.table_number,
                waiter.full_name if waiter else current_user.full_name,
                ticket.ticket_number if ticket else None,
            ),
        }

    sess = (
        await db.execute(
            select(ServiceSession).where(ServiceSession.id == payload.session_id, ServiceSession.restaurant_id == rest_id)
        )
    ).scalar_one_or_none()
    if not sess or sess.status != "ACTIVE":
        raise HTTPException(status_code=404, detail="Active service session not found")

    table = (await db.execute(select(RestaurantTable).where(RestaurantTable.id == sess.table_id))).scalar_one()

    # Load authoritative DB menu items & outlet availability
    menu_ids = [i.menu_item_id for i in payload.items]
    menu_rows = list(
        (await db.execute(select(MenuItem).where(MenuItem.id.in_(menu_ids), MenuItem.restaurant_id == rest_id)))
        .scalars()
        .all()
    )
    menu_map = {m.id: m for m in menu_rows}
    outlet_avail_rows = list(
        (
            await db.execute(
                select(ItemAvailability).where(
                    ItemAvailability.outlet_id == sess.outlet_id,
                    ItemAvailability.menu_item_id.in_(menu_ids),
                )
            )
        )
        .scalars()
        .all()
    )
    outlet_avail_map = {a.menu_item_id: a.is_available for a in outlet_avail_rows}

    for item_in in payload.items:
        m = menu_map.get(item_in.menu_item_id)
        if not m:
            raise HTTPException(status_code=400, detail=f"Invalid menu_item_id: {item_in.menu_item_id}")
        outlet_ok = outlet_avail_map.get(m.id, True)
        if not m.available or not m.is_active or not outlet_ok:
            raise HTTPException(status_code=409, detail=f"{m.name} is currently unavailable and cannot be ordered")

    order = None
    stale_bill = None
    for attempt in range(3):
        max_round = (
            await db.execute(select(func.coalesce(func.max(Order.round_number), 0)).where(Order.session_id == sess.id))
        ).scalar_one()
        round_number = int(max_round) + 1

        total_orders_count = (
            await db.execute(select(func.count(Order.id)).where(Order.restaurant_id == rest_id))
        ).scalar_one()
        suffix = "" if attempt == 0 else f"-{uuid.uuid4().hex[:4].upper()}"
        order_seq = int(total_orders_count) + 101 + attempt
        order_number = f"ORD-{table.table_number}-{order_seq}{suffix}"
        ticket_number = f"KOT-{order_seq}{suffix}"

        order = Order(
            order_number=order_number,
            restaurant_id=rest_id,
            outlet_id=sess.outlet_id,
            session_id=sess.id,
            table_id=sess.table_id,
            waiter_id=sess.waiter_id or current_user.id,
            draft_id=payload.draft_id,
            idempotency_key=idem_key,
            payload_hash=req_hash,
            round_number=round_number,
            status="NEW",
            priority=payload.priority,
            special_instructions=payload.special_instructions,
            original_transcript=payload.original_transcript,
            was_corrected=payload.was_corrected,
            subtotal_paise=0,
        )
        db.add(order)
        try:
            await db.flush()
        except IntegrityError as exc:
            await db.rollback()
            raced = (
                await db.execute(
                    select(Order).where(Order.idempotency_key == idem_key).options(selectinload(Order.items))
                )
            ).scalar_one_or_none()
            if raced:
                if not _order_matches_payload(raced, payload, req_hash):
                    raise HTTPException(
                        status_code=409,
                        detail="Conflicting order payload for an already-used idempotency key.",
                    ) from exc
                t = (await db.execute(select(RestaurantTable).where(RestaurantTable.id == raced.table_id))).scalar_one()
                w = (await db.execute(select(User).where(User.id == raced.waiter_id))).scalar_one_or_none()
                kt = (await db.execute(select(KitchenTicket).where(KitchenTicket.order_id == raced.id))).scalar_one_or_none()
                return {
                    "duplicate_prevented": True,
                    "order": _serialize_order(
                        raced,
                        t.table_number,
                        w.full_name if w else current_user.full_name,
                        kt.ticket_number if kt else None,
                    ),
                }
            if attempt == 2:
                raise HTTPException(status_code=409, detail="Concurrent order creation conflict. Please retry.") from exc
            continue

        subtotal_paise = 0
        for item_in in payload.items:
            m = menu_map[item_in.menu_item_id]
            unit_price = m.price_paise
            line_total = unit_price * item_in.quantity
            subtotal_paise += line_total

            oi = OrderItem(
                order_id=order.id,
                menu_item_id=m.id,
                item_code=m.item_code,
                item_name=m.name,
                variant_name=item_in.variant_name,
                quantity=item_in.quantity,
                unit_price_paise=unit_price,
                line_total_paise=line_total,
                customizations=item_in.customizations,
                notes=item_in.notes,
                prep_status="NEW",
            )
            db.add(oi)
            await db.flush()
            for cust in item_in.customizations:
                db.add(OrderItemModifier(order_item_id=oi.id, modifier_name=cust, price_paise=0))

        order.subtotal_paise = subtotal_paise
        table = (await db.execute(select(RestaurantTable).where(RestaurantTable.id == sess.table_id))).scalar_one()
        table.status = "PREPARING"

        if payload.draft_id:
            draft = (await db.execute(select(OrderDraft).where(OrderDraft.id == payload.draft_id))).scalar_one_or_none()
            if draft:
                draft.status = "CONFIRMED"

        ticket = KitchenTicket(
            ticket_number=ticket_number,
            order_id=order.id,
            restaurant_id=rest_id,
            outlet_id=sess.outlet_id,
            status="NEW",
        )
        db.add(ticket)
        db.add(OrderStatusHistory(order_id=order.id, from_status=None, to_status="NEW", changed_by_user_id=current_user.id))

        # Acknowledge wearable if paired
        active_assign = (
            await db.execute(
                select(DeviceAssignment).where(
                    DeviceAssignment.waiter_user_id == current_user.id, DeviceAssignment.is_active == True  # noqa: E712
                )
            )
        ).scalar_one_or_none()
        if active_assign:
            dev = (await db.execute(select(Device).where(Device.id == active_assign.device_id))).scalar_one_or_none()
            if dev:
                dev.last_vibration = "ONE_SHORT"
                dev.led_state = "GREEN"
                dev.last_notification = f"Order {order.order_number} sent to kitchen"
                db.add(
                    DeviceEvent(
                        device_id=dev.id,
                        restaurant_id=rest_id,
                        event_type="ORDER_ACK",
                        led_state="GREEN",
                        vibration_pattern="ONE_SHORT",
                        payload={"order_number": order.order_number},
                    )
                )

        stale_bill = await sync_session_bill_staleness(
            db, sess.id, reason=f"New order round {round_number} ({order.order_number}) added"
        )
        await record_audit_log(
            db,
            action="ORDER_CONFIRMED",
            resource_type="order",
            resource_id=order.id,
            actor=current_user,
            details={"order_number": order.order_number, "round_number": round_number, "subtotal_paise": subtotal_paise},
        )
        try:
            await db.commit()
            break
        except IntegrityError as exc:
            await db.rollback()
            if attempt == 2:
                raise HTTPException(status_code=409, detail="Concurrent order confirmation conflict. Please retry.") from exc

    assert order is not None
    enriched_list = await _load_enriched_orders(db, rest_id, session_id=sess.id)
    created_payload = next(x for x in enriched_list if x["id"] == order.id)

    await ws_manager.broadcast("kitchen", "ORDER_CREATED", created_payload, restaurant_id=rest_id)
    await ws_manager.broadcast("management", "ORDER_CREATED", created_payload, restaurant_id=rest_id)
    await ws_manager.broadcast("waiter", "ORDER_CREATED", created_payload, restaurant_id=rest_id)
    if stale_bill and stale_bill.is_stale:
        await ws_manager.broadcast(
            "management",
            "BILL_STALE",
            {"bill_id": stale_bill.id, "session_id": sess.id, "reason": stale_bill.stale_reason},
            restaurant_id=rest_id,
        )
    return {"duplicate_prevented": False, "order": created_payload}


@router.get("/orders")
async def list_orders(
    session_id: Optional[str] = None,
    status: Optional[str] = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    rest_id = enforce_restaurant_scope(current_user, None)
    statuses = [status] if status else None
    return await _load_enriched_orders(db, rest_id, session_id=session_id, statuses=statuses)


@router.get("/kitchen/orders")
async def list_kitchen_orders(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    rest_id = enforce_restaurant_scope(current_user, None)
    return await _load_enriched_orders(db, rest_id)


@router.patch("/orders/{order_id}")
async def modify_order(
    order_id: str,
    payload: dict,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    rest_id = enforce_restaurant_scope(current_user, None)
    order = (
        await db.execute(select(Order).where(Order.id == order_id, Order.restaurant_id == rest_id))
    ).scalar_one_or_none()
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")
    if "special_instructions" in payload:
        order.special_instructions = payload["special_instructions"]
    if "priority" in payload:
        order.priority = payload["priority"]
    if "is_delayed" in payload:
        order.is_delayed = bool(payload["is_delayed"])
    await db.commit()
    return {"status": "updated", "id": order.id}


@router.patch("/orders/{order_id}/status")
async def update_order_status(
    order_id: str,
    payload: OrderStatusUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    rest_id = enforce_restaurant_scope(current_user, None)
    order = (
        await db.execute(
            select(Order)
            .where(Order.id == order_id, Order.restaurant_id == rest_id)
            .options(selectinload(Order.items))
        )
    ).scalar_one_or_none()
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")

    table = (await db.execute(select(RestaurantTable).where(RestaurantTable.id == order.table_id))).scalar_one()
    rest_settings = (
        await db.execute(select(RestaurantSettings).where(RestaurantSettings.restaurant_id == rest_id))
    ).scalar_one_or_none()
    shared_runner = bool(rest_settings and rest_settings.shared_food_runner_mode)

    target = payload.status.upper()
    if target not in VALID_TRANSITIONS:
        raise HTTPException(status_code=400, detail=f"Unsupported order status: {target}")

    # Server-side authorization for order actions
    if target in ("ACCEPTED", "PREPARING", "READY", "REJECTED"):
        if current_user.role not in ("kitchen_staff", "restaurant_manager", "restaurant_owner", "platform_admin"):
            raise HTTPException(status_code=403, detail="Only kitchen or management staff can perform this action")
    elif target == "SERVED":
        is_owner_waiter = current_user.role == "waiter" and (
            order.waiter_id == current_user.id
            or table.assigned_waiter_id == current_user.id
            or shared_runner
        )
        if not is_owner_waiter and current_user.role not in (
            "kitchen_staff", "restaurant_manager", "restaurant_owner", "platform_admin"
        ):
            raise HTTPException(
                status_code=403,
                detail="Only the assigned waiter, food runner, or kitchen/management staff can mark this order served",
            )
    elif target == "CANCELLED":
        is_owner_waiter = current_user.role == "waiter" and (
            order.waiter_id == current_user.id or table.assigned_waiter_id == current_user.id
        )
        if not is_owner_waiter and current_user.role not in (
            "kitchen_staff", "restaurant_manager", "restaurant_owner", "platform_admin"
        ):
            raise HTTPException(status_code=403, detail="Unauthorized to cancel this order")

    if target == order.status:
        enriched = await _load_enriched_orders(db, rest_id, session_id=order.session_id)
        return next(x for x in enriched if x["id"] == order.id)

    allowed = VALID_TRANSITIONS.get(order.status, set())
    if target not in allowed:
        raise HTTPException(
            status_code=400, detail=f"Invalid order transition from {order.status} to {target}"
        )

    if target in ("READY", "SERVED") and not any(is_item_billable(it) for it in order.items):
        raise HTTPException(
            status_code=400,
            detail="Cannot mark order READY or SERVED when all items are cancelled or unavailable",
        )

    prev = order.status
    order.status = target
    now = utcnow()
    if target == "ACCEPTED":
        order.accepted_at = now
    elif target == "PREPARING":
        order.preparing_at = now
    elif target == "READY":
        order.ready_at = now
        for it in order.items:
            if it.prep_status not in TERMINAL_ITEM_STATUSES:
                it.prep_status = "READY"
    elif target == "SERVED":
        order.served_at = now
        for it in order.items:
            if it.prep_status not in TERMINAL_ITEM_STATUSES:
                it.prep_status = "SERVED"
    elif target in ("CANCELLED", "REJECTED"):
        for it in order.items:
            if it.prep_status not in EXCLUDED_ITEM_STATUSES and it.prep_status != "SERVED":
                it.prep_status = "CANCELLED"

    order.subtotal_paise = compute_order_subtotal_paise(order)

    if payload.kitchen_notes is not None:
        order.kitchen_notes = payload.kitchen_notes

    ticket = (await db.execute(select(KitchenTicket).where(KitchenTicket.order_id == order.id))).scalar_one_or_none()
    if ticket:
        ticket.status = target
        if target == "ACCEPTED" and not ticket.acknowledged_at:
            ticket.acknowledged_at = now

    if target in ("ACCEPTED", "PREPARING"):
        table.status = "PREPARING"
    elif target in ("READY", "SERVED"):
        table.status = "SERVING"

    stale_bill = None
    if target in ("CANCELLED", "REJECTED"):
        stale_bill = await sync_session_bill_staleness(
            db, order.session_id, reason=f"Order {order.order_number} marked {target}"
        )

    db.add(
        OrderStatusHistory(
            order_id=order.id,
            from_status=prev,
            to_status=target,
            changed_by_user_id=current_user.id,
            reason=payload.reason,
        )
    )

    assigned_waiter_id = table.assigned_waiter_id or order.waiter_id

    # When READY -> notify ONLY the assigned waiter + trigger wearable TWO_SHORT vibration & PURPLE LED
    if target == "READY":
        notif = Notification(
            restaurant_id=rest_id,
            user_id=assigned_waiter_id,
            target_role="waiter",
            title=f"Order {order.order_number} Ready",
            message=f"Table {table.table_number} (Round {order.round_number}) is ready for pickup!",
            category="KITCHEN_READY",
            related_entity_type="order",
            related_entity_id=order.id,
        )
        db.add(notif)

        active_assign = (
            await db.execute(
                select(DeviceAssignment).where(
                    DeviceAssignment.waiter_user_id == assigned_waiter_id, DeviceAssignment.is_active == True  # noqa: E712
                )
            )
        ).scalar_one_or_none()
        if active_assign:
            dev = (await db.execute(select(Device).where(Device.id == active_assign.device_id))).scalar_one_or_none()
            if dev:
                dev.led_state = "PURPLE"
                dev.last_vibration = "TWO_SHORT"
                dev.last_notification = f"Table {table.table_number} order READY"
                db.add(
                    DeviceEvent(
                        device_id=dev.id,
                        restaurant_id=rest_id,
                        event_type="ORDER_READY_ALERT",
                        led_state="PURPLE",
                        vibration_pattern="TWO_SHORT",
                        battery_percent=dev.battery_percent,
                        payload={"order_id": order.id, "table_number": table.table_number, "waiter_id": assigned_waiter_id},
                    )
                )
                await ws_manager.broadcast(
                    "device",
                    "KITCHEN_NOTIFICATION",
                    {
                        "device_code": dev.device_code,
                        "led_state": "PURPLE",
                        "vibration_pattern": "TWO_SHORT",
                        "message": dev.last_notification,
                    },
                    restaurant_id=rest_id,
                    device_code=dev.device_code,
                )

    await record_audit_log(
        db,
        action="ORDER_STATUS_CHANGED",
        resource_type="order",
        resource_id=order.id,
        actor=current_user,
        details={"from": prev, "to": target},
    )
    await db.commit()

    enriched = await _load_enriched_orders(db, rest_id, session_id=order.session_id)
    updated_payload = next(x for x in enriched if x["id"] == order.id)

    await ws_manager.broadcast("kitchen", "ORDER_UPDATED", updated_payload, restaurant_id=rest_id)
    await ws_manager.broadcast("waiter", "ORDER_UPDATED", updated_payload, restaurant_id=rest_id)
    await ws_manager.broadcast("management", "ORDER_UPDATED", updated_payload, restaurant_id=rest_id)
    if stale_bill and stale_bill.is_stale:
        await ws_manager.broadcast(
            "management",
            "BILL_STALE",
            {"bill_id": stale_bill.id, "session_id": order.session_id, "reason": stale_bill.stale_reason},
            restaurant_id=rest_id,
        )
    if target == "READY":
        ready_event_data = {
            "order_id": order.id,
            "order_number": order.order_number,
            "table_number": table.table_number,
            "waiter_id": assigned_waiter_id,
            "shared_food_runner_mode": shared_runner,
        }
        await ws_manager.broadcast(
            "notifications",
            "ORDER_READY",
            ready_event_data,
            restaurant_id=rest_id,
            user_id=None if shared_runner else assigned_waiter_id,
        )
    return updated_payload


@router.patch("/orders/{order_id}/items/{item_id}")
async def update_order_item_status(
    order_id: str,
    item_id: str,
    payload: OrderItemStatusUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    rest_id = enforce_restaurant_scope(current_user, None)
    order = (
        await db.execute(
            select(Order)
            .where(Order.id == order_id, Order.restaurant_id == rest_id)
            .options(selectinload(Order.items))
        )
    ).scalar_one_or_none()
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")

    item = next((it for it in order.items if it.id == item_id), None)
    if not item:
        raise HTTPException(status_code=404, detail="Order item not found")

    target_status = payload.prep_status.upper()
    if target_status not in ITEM_STATUSES:
        raise HTTPException(status_code=400, detail=f"Unsupported item status: {target_status}")

    table = (await db.execute(select(RestaurantTable).where(RestaurantTable.id == order.table_id))).scalar_one()
    if target_status in ("PREPARING", "READY", "UNAVAILABLE"):
        if current_user.role not in ("kitchen_staff", "restaurant_manager", "restaurant_owner", "platform_admin"):
            raise HTTPException(status_code=403, detail="Only kitchen or management staff can update kitchen item status")
    elif target_status == "CANCELLED":
        is_owner_waiter = current_user.role == "waiter" and (
            order.waiter_id == current_user.id or table.assigned_waiter_id == current_user.id
        )
        if not is_owner_waiter and current_user.role not in (
            "kitchen_staff", "restaurant_manager", "restaurant_owner", "platform_admin"
        ):
            raise HTTPException(status_code=403, detail="Unauthorized to cancel order item")

    if item.prep_status == target_status:
        return {
            "id": item.id,
            "prep_status": item.prep_status,
            "order_status": order.status,
            "order_subtotal_paise": compute_order_subtotal_paise(order),
        }

    if item.prep_status in TERMINAL_ITEM_STATUSES:
        raise HTTPException(
            status_code=400,
            detail=f"Item {item.item_name} is in terminal state {item.prep_status} and cannot transition to {target_status}",
        )

    allowed_item_targets = VALID_ITEM_TRANSITIONS.get(item.prep_status, set())
    if target_status not in allowed_item_targets:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid item transition from {item.prep_status} to {target_status}",
        )

    item.prep_status = target_status
    order.subtotal_paise = compute_order_subtotal_paise(order)

    # If all items in an active order are now excluded (CANCELLED/UNAVAILABLE), resolve order as CANCELLED
    if not any(is_item_billable(it) for it in order.items) and order.status not in ("SERVED", "CANCELLED", "REJECTED"):
        prev_status = order.status
        order.status = "CANCELLED"
        ticket = (await db.execute(select(KitchenTicket).where(KitchenTicket.order_id == order.id))).scalar_one_or_none()
        if ticket:
            ticket.status = "CANCELLED"
        db.add(
            OrderStatusHistory(
                order_id=order.id,
                from_status=prev_status,
                to_status="CANCELLED",
                changed_by_user_id=current_user.id,
                reason="All items cancelled or unavailable",
            )
        )

    stale_bill = None
    if target_status in EXCLUDED_ITEM_STATUSES:
        stale_bill = await sync_session_bill_staleness(
            db, order.session_id, reason=f"Item {item.item_name} marked {target_status}"
        )

    await record_audit_log(
        db,
        action="ORDER_ITEM_STATUS_CHANGED",
        resource_type="order_item",
        resource_id=item.id,
        actor=current_user,
        details={"order_id": order.id, "item_name": item.item_name, "prep_status": target_status},
    )
    await db.commit()

    enriched = await _load_enriched_orders(db, rest_id, session_id=order.session_id)
    updated_payload = next(x for x in enriched if x["id"] == order.id)

    await ws_manager.broadcast("kitchen", "ORDER_ITEM_UPDATED", {"order_id": order.id, "item_id": item.id, "prep_status": item.prep_status, "order": updated_payload}, restaurant_id=rest_id)
    await ws_manager.broadcast("waiter", "ORDER_UPDATED", updated_payload, restaurant_id=rest_id)
    await ws_manager.broadcast("management", "ORDER_UPDATED", updated_payload, restaurant_id=rest_id)
    if stale_bill and stale_bill.is_stale:
        await ws_manager.broadcast(
            "management",
            "BILL_STALE",
            {"bill_id": stale_bill.id, "session_id": order.session_id, "reason": stale_bill.stale_reason},
            restaurant_id=rest_id,
        )
    return {
        "id": item.id,
        "prep_status": item.prep_status,
        "order_status": order.status,
        "order_subtotal_paise": order.subtotal_paise,
    }


@router.get("/notifications")
async def list_notifications(
    since: Optional[str] = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    rest_id = enforce_restaurant_scope(current_user, None)
    stmt = (
        select(Notification)
        .where(
            Notification.restaurant_id == rest_id,
            (
                (Notification.user_id == current_user.id)
                | ((Notification.user_id == None) & ((Notification.target_role == current_user.role) | (Notification.target_role == None)))  # noqa: E711
            ),
        )
        .order_by(Notification.created_at.desc())
        .limit(50)
    )
    if since:
        from datetime import datetime

        try:
            since_dt = ensure_utc(datetime.fromisoformat(since.replace("Z", "+00:00")))
            if since_dt:
                stmt = stmt.where(Notification.created_at > since_dt)
        except ValueError:
            pass
    rows = list((await db.execute(stmt)).scalars().all())
    return [
        {
            "id": n.id,
            "user_id": n.user_id,
            "title": n.title,
            "message": n.message,
            "category": n.category,
            "related_entity_type": n.related_entity_type,
            "related_entity_id": n.related_entity_id,
            "is_read": n.is_read,
            "created_at": iso_utc(n.created_at),
        }
        for n in rows
    ]


@router.post("/notifications/{notification_id}/read")
async def mark_notification_read(
    notification_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    rest_id = enforce_restaurant_scope(current_user, None)
    notif = (
        await db.execute(
            select(Notification).where(
                Notification.id == notification_id,
                Notification.restaurant_id == rest_id,
            )
        )
    ).scalar_one_or_none()
    if notif and (notif.user_id is None or notif.user_id == current_user.id):
        notif.is_read = True
        await db.commit()
    return {"status": "read"}
