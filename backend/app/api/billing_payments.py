import hashlib
import io
import uuid
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.authentication.security import enforce_restaurant_scope, get_current_user, record_audit_log
from app.config import get_settings
from app.database.session import get_db, iso_utc, utcnow
from app.models import (
    Bill,
    BillItem,
    IntegrationLog,
    MenuItem,
    Payment,
    PaymentEvent,
    PosIntegration,
    Restaurant,
    RestaurantSettings,
    RestaurantTable,
    ServiceSession,
    User,
)
from app.realtime.ws_manager import ws_manager
from app.schemas.common import BillGenerateRequest, PaymentCreateRequest, PaymentVerifyRequest
from app.services.order_billing import (
    collect_session_billable_lines,
    compute_billable_fingerprint,
    is_order_billable,
    load_session_orders,
)

router = APIRouter(prefix="/api", tags=["Billing, Payments & POS"])
settings = get_settings()

PAYMENT_TRANSITIONS: dict[str, set[str]] = {
    "PENDING": {"SUCCEEDED", "FAILED", "TIMED_OUT"},
    "TIMED_OUT": {"SUCCEEDED", "FAILED"},
    "SUCCEEDED": {"REVERSED"},
    "FAILED": set(),
    "REVERSED": set(),
}


def _payment_payload_hash(bill_id: str, method: str, amount_paise: int) -> str:
    return hashlib.sha256(f"{bill_id}:{method.upper()}:{int(amount_paise)}".encode("utf-8")).hexdigest()


async def _serialize_bill(db: AsyncSession, bill: Bill) -> dict:
    items = list((await db.execute(select(BillItem).where(BillItem.bill_id == bill.id))).scalars().all())
    payments = list(
        (await db.execute(select(Payment).where(Payment.bill_id == bill.id).order_by(Payment.created_at))).scalars().all()
    )
    table = (await db.execute(select(RestaurantTable).where(RestaurantTable.id == bill.table_id))).scalar_one_or_none()
    sess = (await db.execute(select(ServiceSession).where(ServiceSession.id == bill.session_id))).scalar_one_or_none()
    orders = await load_session_orders(db, bill.session_id)
    live_fp = compute_billable_fingerprint(orders)
    is_stale = bool(bill.is_stale or (bill.orders_fingerprint and bill.orders_fingerprint != live_fp))
    return {
        "id": bill.id,
        "bill_number": bill.bill_number,
        "session_id": bill.session_id,
        "session_status": sess.status if sess else "ACTIVE",
        "table_id": bill.table_id,
        "table_number": table.table_number if table else "?",
        "version": bill.version,
        "is_stale": is_stale,
        "stale_reason": bill.stale_reason if is_stale else "",
        "subtotal_paise": bill.subtotal_paise,
        "cgst_paise": bill.cgst_paise,
        "sgst_paise": bill.sgst_paise,
        "service_charge_paise": bill.service_charge_paise,
        "discount_paise": bill.discount_paise,
        "adjustment_paise": bill.adjustment_paise,
        "total_paise": bill.total_paise,
        "paid_paise": bill.paid_paise,
        "remaining_paise": bill.remaining_paise,
        "status": bill.status,
        "split_count": bill.split_count,
        "adjustment_reason": bill.adjustment_reason,
        "created_at": iso_utc(bill.created_at),
        "paid_at": iso_utc(bill.paid_at),
        "items": [
            {
                "id": bi.id,
                "order_id": bi.order_id,
                "item_name": bi.item_name,
                "quantity": bi.quantity,
                "unit_price_paise": bi.unit_price_paise,
                "line_total_paise": bi.line_total_paise,
                "customizations": bi.customizations,
            }
            for bi in items
        ],
        "payments": [
            {
                "id": p.id,
                "payment_reference": p.payment_reference,
                "method": p.method,
                "amount_paise": p.amount_paise,
                "status": p.status,
                "bill_version": p.bill_version,
                "provider": p.provider,
                "is_simulated": p.is_simulated,
                "created_at": iso_utc(p.created_at),
                "verified_at": iso_utc(p.verified_at),
            }
            for p in payments
        ],
    }


@router.post("/bills/generate")
async def generate_bill(
    payload: BillGenerateRequest,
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
    if sess.status != "ACTIVE":
        raise HTTPException(status_code=409, detail="Cannot generate or modify a bill for a closed session")

    orders = await load_session_orders(db, sess.id)
    active_orders = [o for o in orders if is_order_billable(o)]
    if not active_orders:
        raise HTTPException(status_code=400, detail="No confirmed orders found for this session")

    bill_lines, subtotal_paise = collect_session_billable_lines(orders)
    current_fp = compute_billable_fingerprint(orders)

    rest_settings = (
        await db.execute(select(RestaurantSettings).where(RestaurantSettings.restaurant_id == rest_id))
    ).scalar_one_or_none()
    zero_tax = settings.DEMO_ZERO_TAX_MODE if not rest_settings else rest_settings.demo_zero_tax_mode

    if zero_tax:
        cgst_paise = 0
        sgst_paise = 0
        service_charge_paise = 0
        discount_paise = 0
    else:
        cgst_paise = (subtotal_paise * (rest_settings.cgst_rate_bps if rest_settings else 0)) // 10000
        sgst_paise = (subtotal_paise * (rest_settings.sgst_rate_bps if rest_settings else 0)) // 10000
        service_charge_paise = (subtotal_paise * (rest_settings.service_charge_bps if rest_settings else 0)) // 10000
        discount_paise = payload.discount_paise

    total_paise = max(0, subtotal_paise + cgst_paise + sgst_paise + service_charge_paise - discount_paise + payload.adjustment_paise)

    bill = (await db.execute(select(Bill).where(Bill.session_id == sess.id))).scalar_one_or_none()
    if not bill:
        if not bill_lines:
            raise HTTPException(status_code=400, detail="No billable items found for this session")
        bill_count = (await db.execute(select(func.count(Bill.id)).where(Bill.restaurant_id == rest_id))).scalar_one()
        bill = Bill(
            bill_number=f"BILL-{1001 + int(bill_count)}-{uuid.uuid4().hex[:4].upper()}",
            restaurant_id=rest_id,
            outlet_id=sess.outlet_id,
            session_id=sess.id,
            table_id=sess.table_id,
            version=1,
            generated_by_user_id=current_user.id,
        )
        db.add(bill)
        await db.flush()
    else:
        existing_items = list((await db.execute(select(BillItem).where(BillItem.bill_id == bill.id))).scalars().all())
        for ei in existing_items:
            await db.delete(ei)
        await db.flush()
        bill.version = int(bill.version or 1) + 1

    bill.subtotal_paise = subtotal_paise
    bill.cgst_paise = cgst_paise
    bill.sgst_paise = sgst_paise
    bill.service_charge_paise = service_charge_paise
    bill.discount_paise = discount_paise
    bill.adjustment_paise = payload.adjustment_paise
    bill.adjustment_reason = payload.adjustment_reason
    bill.total_paise = total_paise
    bill.split_count = payload.split_count
    bill.is_stale = False
    bill.stale_reason = ""
    bill.orders_fingerprint = current_fp

    for line in bill_lines:
        db.add(BillItem(bill_id=bill.id, **line))
    await db.flush()

    await _reconcile_bill(db, bill, default_unpaid_status="GENERATED")

    table = (await db.execute(select(RestaurantTable).where(RestaurantTable.id == sess.table_id))).scalar_one()
    if bill.status != "PAID":
        table.status = "BILL_REQUESTED"

    db.add(
        IntegrationLog(
            restaurant_id=rest_id,
            integration_type="POS",
            action="BILL_GENERATED",
            status="SUCCESS",
            request_summary={"session_id": sess.id, "bill_version": bill.version},
            response_summary={"bill_number": bill.bill_number, "version": bill.version, "total_paise": total_paise},
        )
    )
    await record_audit_log(
        db,
        action="BILL_GENERATED",
        resource_type="bill",
        resource_id=bill.id,
        actor=current_user,
        details={"bill_number": bill.bill_number, "version": bill.version, "total_paise": total_paise},
    )
    await db.commit()

    serialized = await _serialize_bill(db, bill)
    await ws_manager.broadcast("management", "BILL_GENERATED", serialized, restaurant_id=rest_id)
    await ws_manager.broadcast("waiter", "BILL_GENERATED", serialized, restaurant_id=rest_id)
    return serialized


@router.get("/bills")
async def list_bills(
    status: Optional[str] = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    rest_id = enforce_restaurant_scope(current_user, None)
    stmt = select(Bill).where(Bill.restaurant_id == rest_id).order_by(Bill.created_at.desc())
    if status:
        stmt = stmt.where(Bill.status == status)
    bills = list((await db.execute(stmt)).scalars().all())
    return [await _serialize_bill(db, b) for b in bills]


@router.get("/bills/{bill_id}")
async def get_bill(bill_id: str, current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    rest_id = enforce_restaurant_scope(current_user, None)
    bill = (
        await db.execute(select(Bill).where(Bill.id == bill_id, Bill.restaurant_id == rest_id))
    ).scalar_one_or_none()
    if not bill:
        raise HTTPException(status_code=404, detail="Bill not found")
    return await _serialize_bill(db, bill)


@router.get("/bills/{bill_id}/receipt.pdf")
async def download_receipt_pdf(
    bill_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    rest_id = enforce_restaurant_scope(current_user, None)
    bill = (
        await db.execute(select(Bill).where(Bill.id == bill_id, Bill.restaurant_id == rest_id))
    ).scalar_one_or_none()
    if not bill:
        raise HTTPException(status_code=404, detail="Bill not found")

    data = await _serialize_bill(db, bill)
    restaurant = (await db.execute(select(Restaurant).where(Restaurant.id == rest_id))).scalar_one()

    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    y = 800
    c.setFont("Helvetica-Bold", 16)
    c.drawString(50, y, f"{restaurant.name}")
    y -= 20
    c.setFont("Helvetica", 10)
    c.drawString(50, y, f"{restaurant.address} | {restaurant.phone}")
    y -= 24
    c.setFont("Helvetica-Bold", 12)
    c.drawString(50, y, f"Bill: {data['bill_number']}   Table: {data['table_number']}   Status: {data['status']}")
    y -= 20
    c.line(50, y, 540, y)
    y -= 18

    c.setFont("Helvetica-Bold", 10)
    c.drawString(50, y, "Item")
    c.drawString(300, y, "Qty")
    c.drawString(360, y, "Unit (INR)")
    c.drawString(450, y, "Total (INR)")
    y -= 14
    c.setFont("Helvetica", 10)
    for item in data["items"]:
        cust = f" ({', '.join(item['customizations'])})" if item["customizations"] else ""
        c.drawString(50, y, f"{item['item_name']}{cust}"[:48])
        c.drawString(300, y, str(item["quantity"]))
        c.drawString(360, y, f"{item['unit_price_paise'] / 100:.2f}")
        c.drawString(450, y, f"{item['line_total_paise'] / 100:.2f}")
        y -= 16
        if y < 100:
            c.showPage()
            y = 800

    y -= 8
    c.line(50, y, 540, y)
    y -= 18
    c.setFont("Helvetica-Bold", 11)
    c.drawString(320, y, f"Subtotal: INR {data['subtotal_paise'] / 100:.2f}")
    y -= 16
    c.drawString(320, y, f"Taxes:    INR {(data['cgst_paise'] + data['sgst_paise']) / 100:.2f}")
    y -= 16
    c.drawString(320, y, f"Total:    INR {data['total_paise'] / 100:.2f}")
    y -= 16
    c.drawString(320, y, f"Paid:     INR {data['paid_paise'] / 100:.2f}")
    y -= 16
    c.drawString(320, y, f"Balance:  INR {data['remaining_paise'] / 100:.2f}")
    y -= 26
    c.setFont("Helvetica-Oblique", 9)
    c.drawString(50, y, "Thank you for dining with us! Powered by NEUAURA - Every conversation. Connected.")
    c.showPage()
    c.save()
    buf.seek(0)
    return StreamingResponse(
        buf,
        media_type="application/pdf",
        headers={"Content-Disposition": f"attachment; filename={data['bill_number']}.pdf"},
    )


async def _reconcile_bill(
    db: AsyncSession,
    bill: Bill,
    *,
    default_unpaid_status: str = "PAYMENT_PENDING",
) -> None:
    # Flush pending ORM mutations so payment queries observe updated statuses even with autoflush=False
    await db.flush()
    payments = list(
        (await db.execute(select(Payment).where(Payment.bill_id == bill.id)))
        .scalars()
        .all()
    )
    paid = sum(int(p.amount_paise) for p in payments if p.status == "SUCCEEDED")
    has_pending = any(p.status == "PENDING" for p in payments)
    bill.paid_paise = paid
    bill.remaining_paise = max(0, int(bill.total_paise) - paid)
    table = (await db.execute(select(RestaurantTable).where(RestaurantTable.id == bill.table_id))).scalar_one()

    if bill.is_stale:
        bill.status = "PARTIALLY_PAID" if paid > 0 else "PAYMENT_PENDING"
        bill.paid_at = None
        table.status = "PAYMENT_PENDING"
        return

    if bill.remaining_paise == 0 and not has_pending and (paid > 0 or bill.total_paise == 0):
        bill.status = "PAID"
        bill.paid_at = bill.paid_at or utcnow()
    elif paid > 0:
        bill.status = "PARTIALLY_PAID"
        bill.paid_at = None
        table.status = "PAYMENT_PENDING"
    else:
        bill.status = default_unpaid_status
        bill.paid_at = None
        table.status = "PAYMENT_PENDING"


@router.post("/payments")
async def create_payment(
    payload: PaymentCreateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    rest_id = enforce_restaurant_scope(current_user, None)
    if current_user.role not in ("platform_admin", "restaurant_owner", "restaurant_manager", "cashier"):
        raise HTTPException(status_code=403, detail="Only Cashier or Management can process payments")

    idem_key = (payload.idempotency_key or "").strip()
    if not idem_key:
        raise HTTPException(status_code=400, detail="idempotency_key is required")

    req_hash = _payment_payload_hash(payload.bill_id, payload.method, payload.amount_paise)

    # Idempotency check against duplicate payment events/clicks
    existing = (
        await db.execute(select(Payment).where(Payment.idempotency_key == idem_key))
    ).scalar_one_or_none()
    if existing:
        if existing.payload_hash and existing.payload_hash != req_hash:
            raise HTTPException(
                status_code=409,
                detail="Conflicting payment payload for an already-used idempotency key.",
            )
        bill = (await db.execute(select(Bill).where(Bill.id == existing.bill_id))).scalar_one()
        return {
            "duplicate_prevented": True,
            "payment_id": existing.id,
            "payment_reference": existing.payment_reference,
            "status": existing.status,
            "is_simulated": existing.is_simulated,
            "bill": await _serialize_bill(db, bill),
        }

    bill = (
        await db.execute(select(Bill).where(Bill.id == payload.bill_id, Bill.restaurant_id == rest_id))
    ).scalar_one_or_none()
    if not bill:
        raise HTTPException(status_code=404, detail="Bill not found")

    sess = (await db.execute(select(ServiceSession).where(ServiceSession.id == bill.session_id))).scalar_one_or_none()
    if not sess or sess.status != "ACTIVE":
        raise HTTPException(status_code=409, detail="Cannot record payment for a closed table session")

    # Prevent paying against stale bills or outdated bill versions
    orders = await load_session_orders(db, bill.session_id)
    live_fp = compute_billable_fingerprint(orders)
    if bill.is_stale or (bill.orders_fingerprint and bill.orders_fingerprint != live_fp):
        bill.is_stale = True
        if not bill.stale_reason:
            bill.stale_reason = "Orders changed after bill generation"
        await db.commit()
        raise HTTPException(
            status_code=409,
            detail="Bill is outdated because orders changed. Regenerate the bill before accepting payment.",
        )

    if payload.bill_version is not None and payload.bill_version != bill.version:
        raise HTTPException(
            status_code=409,
            detail=f"Stale bill version: client sent v{payload.bill_version}, current bill is v{bill.version}. Refresh and retry.",
        )

    await _reconcile_bill(db, bill, default_unpaid_status=bill.status)
    if bill.status == "PAID" or bill.remaining_paise == 0:
        raise HTTPException(status_code=409, detail="Bill is already fully paid")

    existing_payments = list((await db.execute(select(Payment).where(Payment.bill_id == bill.id))).scalars().all())
    pending_paise = sum(int(p.amount_paise) for p in existing_payments if p.status == "PENDING")
    available_to_initiate = max(0, bill.remaining_paise - pending_paise)
    if payload.amount_paise > bill.remaining_paise:
        raise HTTPException(
            status_code=400,
            detail=f"Payment amount ({payload.amount_paise} paise) exceeds remaining balance ({bill.remaining_paise} paise)",
        )
    if payload.amount_paise > available_to_initiate:
        raise HTTPException(
            status_code=409,
            detail=f"Another payment ({pending_paise} paise) is pending verification. Verify or fail it before initiating more than {available_to_initiate} paise.",
        )

    method = payload.method.upper()
    if method not in ("CASH", "UPI", "CARD"):
        raise HTTPException(status_code=400, detail="Unsupported payment method")

    is_sim = settings.is_demo_mode or settings.PAYMENT_PROVIDER == "simulator"
    if not is_sim and method in ("UPI", "CARD"):
        outcome = "PENDING"
    else:
        outcome = payload.simulate_outcome.upper()
        if outcome == "TIMEOUT":
            outcome = "TIMED_OUT"
        if outcome not in ("SUCCEEDED", "PENDING", "FAILED", "TIMED_OUT"):
            raise HTTPException(status_code=400, detail="Unsupported simulated payment outcome")

    pay_count = (await db.execute(select(func.count(Payment.id)).where(Payment.restaurant_id == rest_id))).scalar_one()
    payment_ref = f"PAY-{10001 + int(pay_count)}-{uuid.uuid4().hex[:4].upper()}"
    payment = Payment(
        payment_reference=payment_ref,
        idempotency_key=idem_key,
        payload_hash=req_hash,
        bill_version=bill.version,
        restaurant_id=rest_id,
        outlet_id=bill.outlet_id,
        bill_id=bill.id,
        session_id=bill.session_id,
        method=method,
        amount_paise=payload.amount_paise,
        status=outcome,
        provider=settings.PAYMENT_PROVIDER if not is_sim else "simulator",
        is_simulated=is_sim,
        external_txn_id=f"SIM-{payment_ref}" if outcome == "SUCCEEDED" and is_sim else None,
        cashier_user_id=current_user.id,
        verified_at=utcnow() if outcome == "SUCCEEDED" else None,
    )
    db.add(payment)
    try:
        await db.flush()
    except IntegrityError as exc:
        await db.rollback()
        raced = (await db.execute(select(Payment).where(Payment.idempotency_key == idem_key))).scalar_one_or_none()
        if raced:
            if raced.payload_hash and raced.payload_hash != req_hash:
                raise HTTPException(status_code=409, detail="Conflicting payment payload for idempotency key.") from exc
            b = (await db.execute(select(Bill).where(Bill.id == raced.bill_id))).scalar_one()
            return {
                "duplicate_prevented": True,
                "payment_id": raced.id,
                "payment_reference": raced.payment_reference,
                "status": raced.status,
                "is_simulated": raced.is_simulated,
                "bill": await _serialize_bill(db, b),
            }
        raise HTTPException(status_code=409, detail="Concurrent payment conflict. Please retry.") from exc

    db.add(
        PaymentEvent(
            payment_id=payment.id,
            event_type="PAYMENT_INITIATED",
            status=outcome,
            raw_payload={"method": method, "amount_paise": payload.amount_paise, "bill_version": bill.version, "simulated": is_sim},
        )
    )
    await _reconcile_bill(db, bill)
    db.add(
        IntegrationLog(
            restaurant_id=rest_id,
            integration_type="PAYMENT",
            action=f"{method}_PAYMENT",
            status=outcome,
            request_summary={"bill_id": bill.id, "bill_version": bill.version, "amount_paise": payload.amount_paise},
            response_summary={"payment_reference": payment_ref, "status": outcome},
        )
    )
    await record_audit_log(
        db,
        action="PAYMENT_RECORDED",
        resource_type="payment",
        resource_id=payment.id,
        actor=current_user,
        details={"method": method, "amount_paise": payload.amount_paise, "status": outcome, "bill_version": bill.version},
    )
    await db.commit()

    bill_data = await _serialize_bill(db, bill)
    await ws_manager.broadcast("management", "PAYMENT_UPDATED", bill_data, restaurant_id=rest_id)
    await ws_manager.broadcast("waiter", "PAYMENT_UPDATED", bill_data, restaurant_id=rest_id)
    return {
        "duplicate_prevented": False,
        "payment_id": payment.id,
        "payment_reference": payment.payment_reference,
        "status": payment.status,
        "is_simulated": payment.is_simulated,
        "bill": bill_data,
    }


@router.post("/payments/verify")
async def verify_payment(
    payload: PaymentVerifyRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    rest_id = enforce_restaurant_scope(current_user, None)
    if current_user.role not in ("platform_admin", "restaurant_owner", "restaurant_manager", "cashier"):
        raise HTTPException(status_code=403, detail="Unauthorized to verify payments")

    payment = (
        await db.execute(select(Payment).where(Payment.id == payload.payment_id, Payment.restaurant_id == rest_id))
    ).scalar_one_or_none()
    if not payment:
        raise HTTPException(status_code=404, detail="Payment not found")

    target = payload.outcome.upper()
    if target == "TIMEOUT":
        target = "TIMED_OUT"
    if target not in ("SUCCEEDED", "FAILED", "REVERSED", "TIMED_OUT"):
        raise HTTPException(status_code=400, detail=f"Unsupported verification outcome: {target}")

    if payment.status == target:
        bill = (await db.execute(select(Bill).where(Bill.id == payment.bill_id))).scalar_one()
        return {"duplicate_callback_ignored": True, "status": payment.status, "bill": await _serialize_bill(db, bill)}

    allowed = PAYMENT_TRANSITIONS.get(payment.status, set())
    if target not in allowed:
        raise HTTPException(
            status_code=409,
            detail=f"Invalid payment status transition from {payment.status} to {target}",
        )

    bill = (await db.execute(select(Bill).where(Bill.id == payment.bill_id))).scalar_one()

    if target == "SUCCEEDED":
        # Guard against overpayment if another payment already settled the bill
        other_paid = sum(
            int(p.amount_paise)
            for p in (await db.execute(select(Payment).where(Payment.bill_id == bill.id, Payment.id != payment.id))).scalars().all()
            if p.status == "SUCCEEDED"
        )
        if other_paid + int(payment.amount_paise) > int(bill.total_paise):
            raise HTTPException(
                status_code=409,
                detail="Cannot mark payment SUCCEEDED because it would overpay the bill total.",
            )
        payment.verified_at = utcnow()
        if payload.external_txn_id:
            payment.external_txn_id = payload.external_txn_id

    payment.status = target
    await db.flush()

    db.add(
        PaymentEvent(
            payment_id=payment.id,
            event_type="PAYMENT_VERIFIED",
            status=target,
            raw_payload={"external_txn_id": payload.external_txn_id},
        )
    )
    await _reconcile_bill(db, bill)
    await record_audit_log(
        db,
        action="PAYMENT_VERIFIED",
        resource_type="payment",
        resource_id=payment.id,
        actor=current_user,
        details={"status": target, "bill_status": bill.status, "paid_paise": bill.paid_paise},
    )
    await db.commit()

    bill_data = await _serialize_bill(db, bill)
    await ws_manager.broadcast("management", "PAYMENT_UPDATED", bill_data, restaurant_id=rest_id)
    await ws_manager.broadcast("waiter", "PAYMENT_UPDATED", bill_data, restaurant_id=rest_id)
    return {"duplicate_callback_ignored": False, "status": payment.status, "bill": bill_data}


@router.get("/payments")
async def list_payments(current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    rest_id = enforce_restaurant_scope(current_user, None)
    payments = list(
        (await db.execute(select(Payment).where(Payment.restaurant_id == rest_id).order_by(Payment.created_at.desc())))
        .scalars()
        .all()
    )
    return [
        {
            "id": p.id,
            "payment_reference": p.payment_reference,
            "bill_id": p.bill_id,
            "session_id": p.session_id,
            "method": p.method,
            "amount_paise": p.amount_paise,
            "status": p.status,
            "bill_version": p.bill_version,
            "provider": p.provider,
            "is_simulated": p.is_simulated,
            "created_at": iso_utc(p.created_at),
            "verified_at": iso_utc(p.verified_at),
        }
        for p in payments
    ]


@router.get("/pos/status")
async def get_pos_status(current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    rest_id = enforce_restaurant_scope(current_user, None)
    pos = (await db.execute(select(PosIntegration).where(PosIntegration.restaurant_id == rest_id))).scalar_one_or_none()
    logs = list(
        (
            await db.execute(
                select(IntegrationLog)
                .where(IntegrationLog.restaurant_id == rest_id)
                .order_by(IntegrationLog.created_at.desc())
                .limit(20)
            )
        )
        .scalars()
        .all()
    )
    return {
        "provider": pos.provider if pos else "simulator",
        "connection_status": pos.connection_status if pos else "SIMULATED_CONNECTED",
        "last_sync_at": pos.last_sync_at.isoformat() if pos and pos.last_sync_at else None,
        "logs": [
            {
                "id": l.id,
                "integration_type": l.integration_type,
                "action": l.action,
                "status": l.status,
                "response_summary": l.response_summary,
                "created_at": l.created_at.isoformat(),
            }
            for l in logs
        ],
    }


@router.post("/pos/sync-menu")
async def sync_pos_menu(current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    rest_id = enforce_restaurant_scope(current_user, None)
    items_count = (await db.execute(select(func.count(MenuItem.id)).where(MenuItem.restaurant_id == rest_id))).scalar_one()
    pos = (await db.execute(select(PosIntegration).where(PosIntegration.restaurant_id == rest_id))).scalar_one_or_none()
    if pos:
        pos.last_sync_at = utcnow()
    db.add(
        IntegrationLog(
            restaurant_id=rest_id,
            integration_type="POS",
            action="MENU_SYNC",
            status="SUCCESS",
            request_summary={"provider": pos.provider if pos else "simulator"},
            response_summary={"synced_items": int(items_count)},
        )
    )
    await db.commit()
    return {"status": "synced", "synced_items": int(items_count)}
