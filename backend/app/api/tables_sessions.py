from datetime import timedelta
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.authentication.security import enforce_restaurant_scope, get_current_user, record_audit_log
from app.database.session import get_db, utcnow
from app.models import (
    Bill,
    ConsentRecord,
    Order,
    RestaurantTable,
    ServiceRequest,
    ServiceSession,
    User,
)
from app.realtime.ws_manager import ws_manager
from app.schemas.common import (
    ConsentRequest,
    ServiceRequestCreate,
    ServiceRequestUpdate,
    SessionStartRequest,
    TableTransferRequest,
)

router = APIRouter(prefix="/api", tags=["Tables, Sessions & Service Requests"])


@router.get("/tables")
async def list_tables(
    outlet_id: Optional[str] = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    rest_id = enforce_restaurant_scope(current_user, None)
    stmt = select(RestaurantTable).where(
        RestaurantTable.restaurant_id == rest_id, RestaurantTable.is_active == True  # noqa: E712
    )
    if outlet_id:
        stmt = stmt.where(RestaurantTable.outlet_id == outlet_id)
    stmt = stmt.order_by(RestaurantTable.table_number)
    tables = list((await db.execute(stmt)).scalars().all())

    active_sessions = list(
        (
            await db.execute(
                select(ServiceSession).where(
                    ServiceSession.restaurant_id == rest_id, ServiceSession.status == "ACTIVE"
                )
            )
        )
        .scalars()
        .all()
    )
    session_by_table = {s.table_id: s for s in active_sessions}
    session_ids = [s.id for s in active_sessions]

    orders_by_session: dict[str, list[Order]] = {}
    if session_ids:
        orders = list((await db.execute(select(Order).where(Order.session_id.in_(session_ids)))).scalars().all())
        for o in orders:
            orders_by_session.setdefault(o.session_id, []).append(o)

    bills_by_session: dict[str, Bill] = {}
    if session_ids:
        bills = list((await db.execute(select(Bill).where(Bill.session_id.in_(session_ids)))).scalars().all())
        for b in bills:
            bills_by_session[b.session_id] = b

    users = list((await db.execute(select(User).where(User.restaurant_id == rest_id))).scalars().all())
    user_map = {u.id: u.full_name for u in users}

    enriched = []
    for t in tables:
        sess = session_by_table.get(t.id)
        sess_orders = orders_by_session.get(sess.id, []) if sess else []
        bill = bills_by_session.get(sess.id) if sess else None
        active_order_count = sum(1 for o in sess_orders if o.status not in ("CANCELLED", "REJECTED"))
        current_bill_paise = (
            bill.total_paise
            if bill
            else sum(o.subtotal_paise for o in sess_orders if o.status not in ("CANCELLED", "REJECTED"))
        )
        enriched.append(
            {
                "id": t.id,
                "outlet_id": t.outlet_id,
                "table_number": t.table_number,
                "section_name": t.section_name,
                "capacity": t.capacity,
                "status": t.status,
                "assigned_waiter_id": sess.waiter_id if sess else t.assigned_waiter_id,
                "assigned_waiter_name": user_map.get(sess.waiter_id if sess else (t.assigned_waiter_id or "")),
                "active_session": (
                    {
                        "id": sess.id,
                        "customer_count": sess.customer_count,
                        "consent_status": sess.consent_status,
                        "started_at": sess.started_at.isoformat(),
                        "feedback_token": sess.feedback_token,
                        "active_order_count": active_order_count,
                        "current_bill_paise": current_bill_paise,
                    }
                    if sess
                    else None
                ),
            }
        )
    return enriched


@router.post("/sessions")
async def start_service_session(
    payload: SessionStartRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    rest_id = enforce_restaurant_scope(current_user, None)
    table = (
        await db.execute(
            select(RestaurantTable).where(
                RestaurantTable.id == payload.table_id, RestaurantTable.restaurant_id == rest_id
            )
        )
    ).scalar_one_or_none()
    if not table:
        raise HTTPException(status_code=404, detail="Table not found")

    existing = (
        await db.execute(
            select(ServiceSession).where(
                ServiceSession.table_id == table.id, ServiceSession.status == "ACTIVE"
            )
        )
    ).scalar_one_or_none()
    if existing:
        if existing.waiter_id != current_user.id and current_user.role not in (
            "platform_admin", "restaurant_owner", "restaurant_manager", "cashier"
        ):
            raise HTTPException(
                status_code=409,
                detail="This table already has an active session managed by another waiter. Transfer the table first.",
            )
        return {
            "id": existing.id,
            "table_id": existing.table_id,
            "table_number": table.table_number,
            "waiter_id": existing.waiter_id,
            "customer_count": existing.customer_count,
            "status": existing.status,
            "consent_status": existing.consent_status,
            "feedback_token": existing.feedback_token,
            "already_active": True,
        }

    session = ServiceSession(
        restaurant_id=rest_id,
        outlet_id=table.outlet_id,
        table_id=table.id,
        waiter_id=current_user.id,
        device_id=payload.device_id,
        customer_count=payload.customer_count,
        status="ACTIVE",
        consent_status="PENDING",
        feedback_token_expires_at=utcnow() + timedelta(hours=24),
    )
    table.status = "OCCUPIED"
    table.assigned_waiter_id = current_user.id
    db.add(session)
    try:
        await record_audit_log(
            db,
            action="SESSION_STARTED",
            resource_type="service_session",
            resource_id=session.id,
            actor=current_user,
            details={"table_number": table.table_number, "customer_count": payload.customer_count},
        )
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(status_code=409, detail="Table already has an active session.") from exc

    await ws_manager.broadcast(
        "management",
        "SESSION_STARTED",
        {"session_id": session.id, "table_number": table.table_number},
        restaurant_id=rest_id,
    )
    return {
        "id": session.id,
        "table_id": session.table_id,
        "table_number": table.table_number,
        "waiter_id": session.waiter_id,
        "customer_count": session.customer_count,
        "status": session.status,
        "consent_status": session.consent_status,
        "feedback_token": session.feedback_token,
        "already_active": False,
    }


@router.get("/sessions/{session_id}")
async def get_session_details(
    session_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    rest_id = enforce_restaurant_scope(current_user, None)
    sess = (
        await db.execute(
            select(ServiceSession).where(ServiceSession.id == session_id, ServiceSession.restaurant_id == rest_id)
        )
    ).scalar_one_or_none()
    if not sess:
        raise HTTPException(status_code=404, detail="Service session not found")
    table = (await db.execute(select(RestaurantTable).where(RestaurantTable.id == sess.table_id))).scalar_one()
    orders = list(
        (await db.execute(select(Order).where(Order.session_id == sess.id).order_by(Order.round_number))).scalars().all()
    )
    return {
        "id": sess.id,
        "table_id": sess.table_id,
        "table_number": table.table_number,
        "section_name": table.section_name,
        "waiter_id": sess.waiter_id,
        "device_id": sess.device_id,
        "customer_count": sess.customer_count,
        "status": sess.status,
        "consent_status": sess.consent_status,
        "feedback_token": sess.feedback_token,
        "started_at": sess.started_at.isoformat(),
        "ended_at": sess.ended_at.isoformat() if sess.ended_at else None,
        "orders_count": len(orders),
    }


@router.post("/sessions/{session_id}/consent")
async def record_voice_consent(
    session_id: str,
    payload: ConsentRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    rest_id = enforce_restaurant_scope(current_user, None)
    sess = (
        await db.execute(
            select(ServiceSession).where(ServiceSession.id == session_id, ServiceSession.restaurant_id == rest_id)
        )
    ).scalar_one_or_none()
    if not sess:
        raise HTTPException(status_code=404, detail="Session not found")

    sess.consent_status = "GRANTED" if payload.granted else "REFUSED"
    db.add(
        ConsentRecord(
            restaurant_id=rest_id,
            session_id=sess.id,
            granted=payload.granted,
            method=payload.method,
            recorded_by_user_id=current_user.id,
            notes=payload.notes,
        )
    )
    await record_audit_log(
        db,
        action="VOICE_CONSENT_RECORDED",
        resource_type="service_session",
        resource_id=sess.id,
        actor=current_user,
        details={"granted": payload.granted},
    )
    await db.commit()
    return {"session_id": sess.id, "consent_status": sess.consent_status}


@router.patch("/tables/{table_id}/transfer")
async def transfer_table(
    table_id: str,
    payload: TableTransferRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    rest_id = enforce_restaurant_scope(current_user, None)
    table = (
        await db.execute(
            select(RestaurantTable).where(RestaurantTable.id == table_id, RestaurantTable.restaurant_id == rest_id)
        )
    ).scalar_one_or_none()
    if not table:
        raise HTTPException(status_code=404, detail="Table not found")

    target_waiter = (
        await db.execute(
            select(User).where(User.id == payload.target_waiter_id, User.restaurant_id == rest_id, User.is_active == True)  # noqa: E712
        )
    ).scalar_one_or_none()
    if not target_waiter:
        raise HTTPException(status_code=404, detail="Target waiter not found")

    table.assigned_waiter_id = target_waiter.id
    active_sess = (
        await db.execute(select(ServiceSession).where(ServiceSession.table_id == table.id, ServiceSession.status == "ACTIVE"))
    ).scalar_one_or_none()
    if active_sess:
        active_sess.waiter_id = target_waiter.id

    await record_audit_log(
        db,
        action="TABLE_TRANSFERRED",
        resource_type="restaurant_table",
        resource_id=table.id,
        actor=current_user,
        details={"target_waiter_id": target_waiter.id},
    )
    await db.commit()
    await ws_manager.broadcast("waiter", "TABLE_TRANSFERRED", {"table_id": table.id, "target_waiter_id": target_waiter.id}, restaurant_id=rest_id)
    return {"status": "transferred", "table_id": table.id, "assigned_waiter_id": target_waiter.id}


@router.post("/sessions/{session_id}/close")
async def close_session(
    session_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    rest_id = enforce_restaurant_scope(current_user, None)
    sess = (
        await db.execute(
            select(ServiceSession).where(ServiceSession.id == session_id, ServiceSession.restaurant_id == rest_id)
        )
    ).scalar_one_or_none()
    if not sess:
        raise HTTPException(status_code=404, detail="Session not found")

    # Verify outstanding orders & reconciled bills before closing
    orders = list((await db.execute(select(Order).where(Order.session_id == sess.id))).scalars().all())
    unresolved_orders = [o for o in orders if o.status in ("NEW", "ACCEPTED", "PREPARING", "READY")]
    if unresolved_orders:
        raise HTTPException(
            status_code=409,
            detail="Cannot close session while orders are still unserved. Serve or cancel pending orders first.",
        )

    bill = (await db.execute(select(Bill).where(Bill.session_id == sess.id))).scalar_one_or_none()
    if bill and bill.remaining_paise > 0:
        raise HTTPException(
            status_code=409,
            detail=f"Cannot close session with unpaid balance of {bill.remaining_paise} paise.",
        )

    sess.status = "CLOSED"
    sess.ended_at = utcnow()
    table = (await db.execute(select(RestaurantTable).where(RestaurantTable.id == sess.table_id))).scalar_one()
    table.status = "AVAILABLE"

    await record_audit_log(
        db, action="SESSION_CLOSED", resource_type="service_session", resource_id=sess.id, actor=current_user
    )
    await db.commit()
    await ws_manager.broadcast("management", "SESSION_CLOSED", {"session_id": sess.id, "table_number": table.table_number}, restaurant_id=rest_id)
    await ws_manager.broadcast("waiter", "SESSION_CLOSED", {"session_id": sess.id, "table_number": table.table_number}, restaurant_id=rest_id)
    return {"status": "CLOSED", "session_id": sess.id}


@router.get("/service-requests")
async def list_service_requests(
    status: Optional[str] = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    rest_id = enforce_restaurant_scope(current_user, None)
    stmt = select(ServiceRequest).where(ServiceRequest.restaurant_id == rest_id)
    if status:
        stmt = stmt.where(ServiceRequest.status == status)
    stmt = stmt.order_by(ServiceRequest.created_at.desc())
    reqs = list((await db.execute(stmt)).scalars().all())
    tables = list((await db.execute(select(RestaurantTable).where(RestaurantTable.restaurant_id == rest_id))).scalars().all())
    table_map = {t.id: t.table_number for t in tables}

    return [
        {
            "id": r.id,
            "session_id": r.session_id,
            "table_id": r.table_id,
            "table_number": table_map.get(r.table_id, "?"),
            "request_type": r.request_type,
            "description": r.description,
            "priority": r.priority,
            "status": r.status,
            "created_at": r.created_at.isoformat(),
            "completed_at": r.completed_at.isoformat() if r.completed_at else None,
        }
        for r in reqs
    ]


@router.post("/service-requests")
async def create_service_request(
    payload: ServiceRequestCreate,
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
        raise HTTPException(status_code=404, detail="Session not found")

    req = ServiceRequest(
        restaurant_id=rest_id,
        outlet_id=sess.outlet_id,
        session_id=sess.id,
        table_id=sess.table_id,
        assigned_employee_id=sess.waiter_id,
        request_type=payload.request_type,
        description=payload.description,
        priority=payload.priority,
        status="PENDING",
    )
    db.add(req)
    await db.commit()
    await ws_manager.broadcast(
        "waiter",
        "SERVICE_REQUEST_CREATED",
        {"id": req.id, "table_id": req.table_id, "request_type": req.request_type, "description": req.description},
        restaurant_id=rest_id,
    )
    return {"id": req.id, "status": req.status, "request_type": req.request_type, "description": req.description}


@router.patch("/service-requests/{request_id}")
async def update_service_request(
    request_id: str,
    payload: ServiceRequestUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    rest_id = enforce_restaurant_scope(current_user, None)
    req = (
        await db.execute(
            select(ServiceRequest).where(ServiceRequest.id == request_id, ServiceRequest.restaurant_id == rest_id)
        )
    ).scalar_one_or_none()
    if not req:
        raise HTTPException(status_code=404, detail="Service request not found")

    req.status = payload.status
    if payload.status == "COMPLETED":
        req.completed_at = utcnow()
    await db.commit()
    return {"id": req.id, "status": req.status}
