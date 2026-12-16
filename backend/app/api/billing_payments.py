import io
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.authentication.security import enforce_restaurant_scope, get_current_user, record_audit_log
from app.config import get_settings
from app.database.session import get_db, utcnow
from app.models import (
    Bill,
    BillItem,
    IntegrationLog,
    MenuItem,
    Order,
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

router = APIRouter(prefix="/api", tags=["Billing, Payments & POS"])
settings = get_settings()


async def _serialize_bill(db: AsyncSession, bill: Bill) -> dict:
    items = list((await db.execute(select(BillItem).where(BillItem.bill_id == bill.id))).scalars().all())
    payments = list(
        (await db.execute(select(Payment).where(Payment.bill_id == bill.id).order_by(Payment.created_at))).scalars().all()
    )
    table = (await db.execute(select(RestaurantTable).where(RestaurantTable.id == bill.table_id))).scalar_one_or_none()
    return {
        "id": bill.id,
        "bill_number": bill.bill_number,
        "session_id": bill.session_id,
        "table_id": bill.table_id,
        "table_number": table.table_number if table else "?",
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
        "created_at": bill.created_at.isoformat(),
        "paid_at": bill.paid_at.isoformat() if bill.paid_at else None,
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
                "provider": p.provider,
                "is_simulated": p.is_simulated,
                "created_at": p.created_at.isoformat(),
                "verified_at": p.verified_at.isoformat() if p.verified_at else None,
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

    orders = list(
        (
            await db.execute(
                select(Order)
                .where(Order.session_id == sess.id, Order.status.notin_(["CANCELLED", "REJECTED"]))
                .options(selectinload(Order.items))
                .order_by(Order.round_number)
            )
        )
        .scalars()
        .all()
    )
    if not orders:
        raise HTTPException(status_code=400, detail="No confirmed orders found for this session")

    rest_settings = (
        await db.execute(select(RestaurantSettings).where(RestaurantSettings.restaurant_id == rest_id))
    ).scalar_one_or_none()
    zero_tax = settings.DEMO_ZERO_TAX_MODE if not rest_settings else rest_settings.demo_zero_tax_mode

    subtotal_paise = 0
    bill_lines: list[dict] = []
    for o in orders:
        for it in o.items:
            if it.prep_status in ("CANCELLED", "UNAVAILABLE"):
                continue
            subtotal_paise += it.line_total_paise
            bill_lines.append(
                {
                    "order_id": o.id,
                    "order_item_id": it.id,
                    "item_name": it.item_name,
                    "quantity": it.quantity,
                    "unit_price_paise": it.unit_price_paise,
                    "line_total_paise": it.line_total_paise,
                    "customizations": it.customizations,
                }
            )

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
        bill_count = (await db.execute(select(func.count(Bill.id)).where(Bill.restaurant_id == rest_id))).scalar_one()
        bill = Bill(
            bill_number=f"BILL-{1001 + int(bill_count)}",
            restaurant_id=rest_id,
            outlet_id=sess.outlet_id,
            session_id=sess.id,
            table_id=sess.table_id,
            generated_by_user_id=current_user.id,
        )
        db.add(bill)
        await db.flush()
    else:
        # Clear previous bill_items to rebuild cleanly for multi-round additions
        existing_items = list((await db.execute(select(BillItem).where(BillItem.bill_id == bill.id))).scalars().all())
        for ei in existing_items:
            await db.delete(ei)
        await db.flush()

    bill.subtotal_paise = subtotal_paise
    bill.cgst_paise = cgst_paise
    bill.sgst_paise = sgst_paise
    bill.service_charge_paise = service_charge_paise
    bill.discount_paise = discount_paise
    bill.adjustment_paise = payload.adjustment_paise
    bill.adjustment_reason = payload.adjustment_reason
    bill.total_paise = total_paise
    bill.split_count = payload.split_count
    bill.remaining_paise = max(0, total_paise - bill.paid_paise)
    bill.status = (
        "PAID"
        if bill.remaining_paise == 0 and bill.paid_paise > 0
        else ("PARTIALLY_PAID" if bill.paid_paise > 0 else "GENERATED")
    )

    for line in bill_lines:
        db.add(BillItem(bill_id=bill.id, **line))

    table = (await db.execute(select(RestaurantTable).where(RestaurantTable.id == sess.table_id))).scalar_one()
    if bill.status != "PAID":
        table.status = "BILL_REQUESTED"

    db.add(
        IntegrationLog(
            restaurant_id=rest_id,
            integration_type="POS",
            action="BILL_GENERATED",
            status="SUCCESS",
            request_summary={"session_id": sess.id},
            response_summary={"bill_number": bill.bill_number, "total_paise": total_paise},
        )
    )
    await record_audit_log(
        db,
        action="BILL_GENERATED",
        resource_type="bill",
        resource_id=bill.id,
        actor=current_user,
        details={"bill_number": bill.bill_number, "total_paise": total_paise},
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


async def _reconcile_bill(db: AsyncSession, bill: Bill) -> None:
    payments = list(
        (await db.execute(select(Payment).where(Payment.bill_id == bill.id, Payment.status == "SUCCEEDED")))
        .scalars()
        .all()
    )
    paid = sum(p.amount_paise for p in payments)
    bill.paid_paise = paid
    bill.remaining_paise = max(0, bill.total_paise - paid)
    table = (await db.execute(select(RestaurantTable).where(RestaurantTable.id == bill.table_id))).scalar_one()

    if bill.remaining_paise == 0 and bill.total_paise >= 0 and paid >= bill.total_paise:
        bill.status = "PAID"
        bill.paid_at = utcnow()
    elif paid > 0:
        bill.status = "PARTIALLY_PAID"
        table.status = "PAYMENT_PENDING"
    else:
        bill.status = "PAYMENT_PENDING"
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

    # Idempotency check against duplicate payment events/clicks
    existing = (
        await db.execute(select(Payment).where(Payment.idempotency_key == payload.idempotency_key))
    ).scalar_one_or_none()
    if existing:
        bill = (await db.execute(select(Bill).where(Bill.id == existing.bill_id))).scalar_one()
        return {
            "duplicate_prevented": True,
            "payment_id": existing.id,
            "payment_reference": existing.payment_reference,
            "status": existing.status,
            "bill": await _serialize_bill(db, bill),
        }

    bill = (
        await db.execute(select(Bill).where(Bill.id == payload.bill_id, Bill.restaurant_id == rest_id))
    ).scalar_one_or_none()
    if not bill:
        raise HTTPException(status_code=404, detail="Bill not found")
    if bill.status == "PAID":
        raise HTTPException(status_code=409, detail="Bill is already fully paid")
    if payload.amount_paise > bill.remaining_paise:
        raise HTTPException(
            status_code=400,
            detail=f"Payment amount ({payload.amount_paise} paise) exceeds remaining balance ({bill.remaining_paise} paise)",
        )

    method = payload.method.upper()
    if method not in ("CASH", "UPI", "CARD"):
        raise HTTPException(status_code=400, detail="Unsupported payment method")

    is_sim = settings.is_demo_mode or settings.PAYMENT_PROVIDER == "simulator"
    if not is_sim and method in ("UPI", "CARD"):
        # Connected live gateway requires pending status until verified webhook/provider callback
        outcome = "PENDING"
    else:
        outcome = payload.simulate_outcome.upper()
        if outcome == "TIMEOUT":
            outcome = "TIMED_OUT"

    pay_count = (await db.execute(select(func.count(Payment.id)).where(Payment.restaurant_id == rest_id))).scalar_one()
    payment_ref = f"PAY-{10001 + int(pay_count)}"
    payment = Payment(
        payment_reference=payment_ref,
        idempotency_key=payload.idempotency_key,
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
    await db.flush()

    db.add(
        PaymentEvent(
            payment_id=payment.id,
            event_type="PAYMENT_INITIATED",
            status=outcome,
            raw_payload={"method": method, "amount_paise": payload.amount_paise, "simulated": is_sim},
        )
    )
    await _reconcile_bill(db, bill)
    db.add(
        IntegrationLog(
            restaurant_id=rest_id,
            integration_type="PAYMENT",
            action=f"{method}_PAYMENT",
            status=outcome,
            request_summary={"bill_id": bill.id, "amount_paise": payload.amount_paise},
            response_summary={"payment_reference": payment_ref, "status": outcome},
        )
    )
    await record_audit_log(
        db,
        action="PAYMENT_RECORDED",
        resource_type="payment",
        resource_id=payment.id,
        actor=current_user,
        details={"method": method, "amount_paise": payload.amount_paise, "status": outcome},
    )
    await db.commit()

    bill_data = await _serialize_bill(db, bill)
    await ws_manager.broadcast("management", "PAYMENT_UPDATED", bill_data, restaurant_id=rest_id)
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
    if payment.status == target:
        bill = (await db.execute(select(Bill).where(Bill.id == payment.bill_id))).scalar_one()
        return {"duplicate_callback_ignored": True, "status": payment.status, "bill": await _serialize_bill(db, bill)}

    payment.status = target
    if target == "SUCCEEDED":
        payment.verified_at = utcnow()
        if payload.external_txn_id:
            payment.external_txn_id = payload.external_txn_id

    db.add(
        PaymentEvent(
            payment_id=payment.id,
            event_type="PAYMENT_VERIFIED",
            status=target,
            raw_payload={"external_txn_id": payload.external_txn_id},
        )
    )
    bill = (await db.execute(select(Bill).where(Bill.id == payment.bill_id))).scalar_one()
    await _reconcile_bill(db, bill)
    await db.commit()

    bill_data = await _serialize_bill(db, bill)
    await ws_manager.broadcast("management", "PAYMENT_UPDATED", bill_data, restaurant_id=rest_id)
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
            "provider": p.provider,
            "is_simulated": p.is_simulated,
            "created_at": p.created_at.isoformat(),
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
