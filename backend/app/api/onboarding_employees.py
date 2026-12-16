from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.authentication.security import (
    enforce_restaurant_scope,
    get_current_user,
    hash_password,
    record_audit_log,
    require_roles,
)
from app.database.session import get_db, utcnow
from app.models import (
    AiInsight,
    AudioProcessingEvent,
    AuditLog,
    Bill,
    BillItem,
    ConsentRecord,
    Conversation,
    ConversationMessage,
    Employee,
    Feedback,
    FeedbackAspect,
    IntegrationLog,
    KitchenTicket,
    Notification,
    Order,
    OrderDraft,
    OrderItem,
    OrderItemModifier,
    OrderStatusHistory,
    Outlet,
    Payment,
    PaymentEvent,
    Restaurant,
    RestaurantSettings,
    RestaurantTable,
    SentimentResult,
    ServiceRequest,
    ServiceSession,
    Shift,
    TableSection,
    Translation,
    User,
)
from app.schemas.common import (
    EmployeeCreateRequest,
    EmployeeUpdateRequest,
    OnboardingRequest,
    OutletCreateRequest,
)

router = APIRouter(prefix="/api", tags=["Onboarding, Outlets & Employees"])


@router.get("/restaurants/current")
async def get_current_restaurant(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    rest_id = enforce_restaurant_scope(current_user, None)
    restaurant = (await db.execute(select(Restaurant).where(Restaurant.id == rest_id))).scalar_one_or_none()
    if not restaurant:
        raise HTTPException(status_code=404, detail="Restaurant not found")
    settings_row = (
        await db.execute(select(RestaurantSettings).where(RestaurantSettings.restaurant_id == rest_id))
    ).scalar_one_or_none()
    outlets = list(
        (await db.execute(select(Outlet).where(Outlet.restaurant_id == rest_id))).scalars().all()
    )
    return {
        "restaurant": {
            "id": restaurant.id,
            "name": restaurant.name,
            "owner_name": restaurant.owner_name,
            "city": restaurant.city,
            "address": restaurant.address,
            "phone": restaurant.phone,
            "email": restaurant.email,
            "logo_url": restaurant.logo_url,
            "currency": restaurant.currency,
            "timezone": restaurant.timezone,
            "supported_languages": restaurant.supported_languages,
            "onboarding_completed": restaurant.onboarding_completed,
            "onboarding_step": restaurant.onboarding_step,
        },
        "settings": {
            "cgst_rate_bps": settings_row.cgst_rate_bps if settings_row else 0,
            "sgst_rate_bps": settings_row.sgst_rate_bps if settings_row else 0,
            "service_charge_bps": settings_row.service_charge_bps if settings_row else 0,
            "default_discount_bps": settings_row.default_discount_bps if settings_row else 0,
            "demo_zero_tax_mode": settings_row.demo_zero_tax_mode if settings_row else True,
            "payment_methods": settings_row.payment_methods if settings_row else ["CASH", "UPI", "CARD"],
            "require_recording_consent": settings_row.require_recording_consent if settings_row else True,
            "delete_audio_after_processing": settings_row.delete_audio_after_processing if settings_row else True,
            "transcript_retention_days": settings_row.transcript_retention_days if settings_row else 30,
            "pos_provider": settings_row.pos_provider if settings_row else "simulator",
            "delay_threshold_minutes": settings_row.delay_threshold_minutes if settings_row else 15,
        },
        "outlets": [
            {
                "id": o.id,
                "name": o.name,
                "code": o.code,
                "address": o.address,
                "phone": o.phone,
                "business_hours": o.business_hours,
                "is_active": o.is_active,
            }
            for o in outlets
        ],
    }


@router.post("/restaurants/onboarding")
async def save_onboarding(
    payload: OnboardingRequest,
    current_user: User = Depends(require_roles("platform_admin", "restaurant_owner", "restaurant_manager")),
    db: AsyncSession = Depends(get_db),
):
    rest_id = enforce_restaurant_scope(current_user, None)
    restaurant = (await db.execute(select(Restaurant).where(Restaurant.id == rest_id))).scalar_one()
    restaurant.name = payload.restaurant_name
    restaurant.owner_name = payload.owner_name
    restaurant.city = payload.city
    restaurant.address = payload.address
    restaurant.phone = payload.phone
    restaurant.email = payload.email
    restaurant.logo_url = payload.logo_url
    restaurant.supported_languages = payload.supported_languages
    restaurant.onboarding_step = payload.onboarding_step
    restaurant.onboarding_completed = payload.onboarding_completed

    settings_row = (
        await db.execute(select(RestaurantSettings).where(RestaurantSettings.restaurant_id == rest_id))
    ).scalar_one_or_none()
    if settings_row:
        settings_row.cgst_rate_bps = payload.cgst_rate_bps
        settings_row.sgst_rate_bps = payload.sgst_rate_bps
        settings_row.service_charge_bps = payload.service_charge_bps
        settings_row.demo_zero_tax_mode = payload.demo_zero_tax_mode
        settings_row.payment_methods = payload.payment_methods

    # Ensure primary outlet & sections exist
    outlet = (
        await db.execute(select(Outlet).where(Outlet.restaurant_id == rest_id, Outlet.code == payload.outlet_code))
    ).scalar_one_or_none()
    if not outlet:
        outlet = Outlet(
            restaurant_id=rest_id,
            name=payload.outlet_name,
            code=payload.outlet_code,
            address=payload.address,
            phone=payload.phone,
            business_hours=payload.business_hours,
        )
        db.add(outlet)
        await db.flush()
    else:
        outlet.name = payload.outlet_name
        outlet.business_hours = payload.business_hours

    for idx, sec_name in enumerate(payload.sections):
        sec = (
            await db.execute(
                select(TableSection).where(TableSection.outlet_id == outlet.id, TableSection.name == sec_name)
            )
        ).scalar_one_or_none()
        if not sec:
            db.add(TableSection(restaurant_id=rest_id, outlet_id=outlet.id, name=sec_name, sort_order=idx))

    await record_audit_log(
        db,
        action="ONBOARDING_UPDATED",
        resource_type="restaurant",
        resource_id=rest_id,
        actor=current_user,
        details={"step": payload.onboarding_step, "completed": payload.onboarding_completed},
    )
    await db.commit()
    return {"status": "saved", "restaurant_id": rest_id, "outlet_id": outlet.id}


@router.patch("/restaurants/settings")
async def update_restaurant_settings(
    payload: dict,
    current_user: User = Depends(require_roles("platform_admin", "restaurant_owner", "restaurant_manager")),
    db: AsyncSession = Depends(get_db),
):
    rest_id = enforce_restaurant_scope(current_user, None)
    row = (
        await db.execute(select(RestaurantSettings).where(RestaurantSettings.restaurant_id == rest_id))
    ).scalar_one()
    allowed_fields = {
        "cgst_rate_bps", "sgst_rate_bps", "service_charge_bps", "default_discount_bps",
        "demo_zero_tax_mode", "payment_methods", "require_recording_consent",
        "delete_audio_after_processing", "transcript_retention_days", "delay_threshold_minutes",
    }
    for k, v in payload.items():
        if k in allowed_fields:
            setattr(row, k, v)
    await record_audit_log(
        db,
        action="SETTINGS_UPDATED",
        resource_type="restaurant_settings",
        resource_id=row.id,
        actor=current_user,
        details=payload,
    )
    await db.commit()
    return {"status": "updated"}


@router.get("/outlets")
async def list_outlets(current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    rest_id = enforce_restaurant_scope(current_user, None)
    outlets = list((await db.execute(select(Outlet).where(Outlet.restaurant_id == rest_id))).scalars().all())
    return [
        {
            "id": o.id,
            "name": o.name,
            "code": o.code,
            "address": o.address,
            "phone": o.phone,
            "business_hours": o.business_hours,
            "is_active": o.is_active,
        }
        for o in outlets
    ]


@router.post("/outlets")
async def create_outlet(
    payload: OutletCreateRequest,
    current_user: User = Depends(require_roles("platform_admin", "restaurant_owner")),
    db: AsyncSession = Depends(get_db),
):
    rest_id = enforce_restaurant_scope(current_user, None)
    outlet = Outlet(
        restaurant_id=rest_id,
        name=payload.name,
        code=payload.code,
        address=payload.address,
        phone=payload.phone,
        business_hours=payload.business_hours,
    )
    db.add(outlet)
    await db.flush()
    # Create default section and 6 starter tables for new outlet
    sec = TableSection(restaurant_id=rest_id, outlet_id=outlet.id, name="Main Hall", sort_order=0)
    db.add(sec)
    await db.flush()
    for num in range(1, 7):
        db.add(
            RestaurantTable(
                restaurant_id=rest_id,
                outlet_id=outlet.id,
                section_id=sec.id,
                section_name="Main Hall",
                table_number=f"{num:02d}",
                capacity=4,
            )
        )
    await record_audit_log(
        db, action="OUTLET_CREATED", resource_type="outlet", resource_id=outlet.id, actor=current_user
    )
    await db.commit()
    return {"id": outlet.id, "name": outlet.name, "code": outlet.code}


@router.get("/employees")
async def list_employees(
    current_user: User = Depends(require_roles("platform_admin", "restaurant_owner", "restaurant_manager", "waiter")),
    db: AsyncSession = Depends(get_db),
):
    rest_id = enforce_restaurant_scope(current_user, None)
    rows = (
        await db.execute(
            select(Employee, User)
            .join(User, Employee.user_id == User.id)
            .where(Employee.restaurant_id == rest_id)
            .order_by(Employee.employee_code)
        )
    ).all()
    return [
        {
            "id": emp.id,
            "user_id": usr.id,
            "username": usr.username,
            "email": usr.email,
            "full_name": usr.full_name,
            "role": usr.role,
            "employee_code": emp.employee_code,
            "assigned_section": emp.assigned_section,
            "shift_label": emp.shift_label,
            "is_on_duty": emp.is_on_duty,
            "is_active": usr.is_active,
            "preferred_language": usr.preferred_language,
            "outlet_id": emp.outlet_id,
        }
        for emp, usr in rows
    ]


@router.post("/employees")
async def create_employee(
    payload: EmployeeCreateRequest,
    current_user: User = Depends(require_roles("platform_admin", "restaurant_owner", "restaurant_manager")),
    db: AsyncSession = Depends(get_db),
):
    rest_id = enforce_restaurant_scope(current_user, None)
    existing = (await db.execute(select(User).where(User.username == payload.username))).scalar_one_or_none()
    if existing:
        raise HTTPException(status_code=409, detail="Username already exists")

    outlet_id = payload.outlet_id or current_user.outlet_id
    if not outlet_id:
        first_outlet = (await db.execute(select(Outlet).where(Outlet.restaurant_id == rest_id))).scalars().first()
        outlet_id = first_outlet.id

    user = User(
        restaurant_id=rest_id,
        outlet_id=outlet_id,
        username=payload.username,
        email=payload.email,
        full_name=payload.full_name,
        password_hash=hash_password(payload.password),
        role=payload.role,
        preferred_language=payload.preferred_language,
        phone=payload.phone,
        is_active=True,
    )
    db.add(user)
    await db.flush()

    emp = Employee(
        user_id=user.id,
        restaurant_id=rest_id,
        outlet_id=outlet_id,
        employee_code=payload.employee_code,
        assigned_section=payload.assigned_section,
        shift_label=payload.shift_label,
        is_on_duty=True,
    )
    db.add(emp)
    await record_audit_log(
        db,
        action="EMPLOYEE_CREATED",
        resource_type="employee",
        resource_id=emp.id,
        actor=current_user,
        details={"username": user.username, "role": user.role},
    )
    await db.commit()
    return {"id": emp.id, "user_id": user.id, "username": user.username, "role": user.role}


@router.patch("/employees/{employee_id}")
async def update_employee(
    employee_id: str,
    payload: EmployeeUpdateRequest,
    current_user: User = Depends(require_roles("platform_admin", "restaurant_owner", "restaurant_manager")),
    db: AsyncSession = Depends(get_db),
):
    rest_id = enforce_restaurant_scope(current_user, None)
    emp = (
        await db.execute(select(Employee).where(Employee.id == employee_id, Employee.restaurant_id == rest_id))
    ).scalar_one_or_none()
    if not emp:
        raise HTTPException(status_code=404, detail="Employee not found")
    user = (await db.execute(select(User).where(User.id == emp.user_id))).scalar_one()

    if payload.full_name is not None:
        user.full_name = payload.full_name
    if payload.role is not None:
        user.role = payload.role
    if payload.is_active is not None:
        user.is_active = payload.is_active
    if payload.preferred_language is not None:
        user.preferred_language = payload.preferred_language
    if payload.assigned_section is not None:
        emp.assigned_section = payload.assigned_section
    if payload.shift_label is not None:
        emp.shift_label = payload.shift_label
    if payload.is_on_duty is not None:
        emp.is_on_duty = payload.is_on_duty

    await record_audit_log(
        db, action="EMPLOYEE_UPDATED", resource_type="employee", resource_id=emp.id, actor=current_user
    )
    await db.commit()
    return {"status": "updated", "id": emp.id}


@router.get("/shifts")
async def list_shifts(current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    rest_id = enforce_restaurant_scope(current_user, None)
    shifts = list(
        (await db.execute(select(Shift).where(Shift.restaurant_id == rest_id).order_by(Shift.started_at.desc()))).scalars().all()
    )
    return [
        {
            "id": s.id,
            "employee_id": s.employee_id,
            "status": s.status,
            "started_at": s.started_at.isoformat(),
            "ended_at": s.ended_at.isoformat() if s.ended_at else None,
            "notes": s.notes,
        }
        for s in shifts
    ]


@router.post("/shifts/start")
async def start_shift(current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    rest_id = enforce_restaurant_scope(current_user, None)
    emp = (await db.execute(select(Employee).where(Employee.user_id == current_user.id))).scalar_one_or_none()
    if not emp:
        raise HTTPException(status_code=404, detail="Employee profile not found")

    active_shift = (
        await db.execute(select(Shift).where(Shift.employee_id == emp.id, Shift.status == "ACTIVE"))
    ).scalar_one_or_none()
    if active_shift:
        return {"id": active_shift.id, "status": "ACTIVE", "started_at": active_shift.started_at.isoformat()}

    shift = Shift(restaurant_id=rest_id, outlet_id=emp.outlet_id, employee_id=emp.id, status="ACTIVE")
    emp.is_on_duty = True
    db.add(shift)
    await record_audit_log(db, action="SHIFT_STARTED", resource_type="shift", resource_id=shift.id, actor=current_user)
    await db.commit()
    return {"id": shift.id, "status": "ACTIVE", "started_at": shift.started_at.isoformat()}


@router.post("/shifts/end")
async def end_shift(current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    emp = (await db.execute(select(Employee).where(Employee.user_id == current_user.id))).scalar_one_or_none()
    if not emp:
        raise HTTPException(status_code=404, detail="Employee profile not found")
    active_shift = (
        await db.execute(select(Shift).where(Shift.employee_id == emp.id, Shift.status == "ACTIVE"))
    ).scalar_one_or_none()
    if active_shift:
        active_shift.status = "ENDED"
        active_shift.ended_at = utcnow()
    emp.is_on_duty = False
    await db.commit()
    return {"status": "ENDED"}


@router.get("/audit-logs")
async def get_audit_logs(
    limit: int = 100,
    current_user: User = Depends(require_roles("platform_admin", "restaurant_owner", "restaurant_manager")),
    db: AsyncSession = Depends(get_db),
):
    rest_id = enforce_restaurant_scope(current_user, None)
    logs = list(
        (
            await db.execute(
                select(AuditLog)
                .where(AuditLog.restaurant_id == rest_id)
                .order_by(AuditLog.created_at.desc())
                .limit(min(limit, 300))
            )
        )
        .scalars()
        .all()
    )
    return [
        {
            "id": l.id,
            "action": l.action,
            "actor_role": l.actor_role,
            "resource_type": l.resource_type,
            "resource_id": l.resource_id,
            "details": l.details,
            "created_at": l.created_at.isoformat(),
        }
        for l in logs
    ]


@router.post("/admin/demo/reset-transactions")
async def reset_demo_transactions(
    current_user: User = Depends(require_roles("platform_admin", "restaurant_owner", "restaurant_manager")),
    db: AsyncSession = Depends(get_db),
):
    """Clears transactional records for clean isolated evaluation while preserving master menu, staff, tables & devices."""
    rest_id = enforce_restaurant_scope(current_user, None)
    for model in (
        PaymentEvent, Payment, BillItem, Bill,
        FeedbackAspect, SentimentResult, Feedback,
        KitchenTicket, OrderStatusHistory, OrderItemModifier, OrderItem, Order, OrderDraft,
        ServiceRequest, ConversationMessage, Conversation, ConsentRecord,
        AudioProcessingEvent, Translation, Notification, AiInsight, IntegrationLog,
        ServiceSession,
    ):
        if hasattr(model, "restaurant_id"):
            await db.execute(delete(model).where(model.restaurant_id == rest_id))
        else:
            await db.execute(delete(model))

    tables = list((await db.execute(select(RestaurantTable).where(RestaurantTable.restaurant_id == rest_id))).scalars().all())
    for t in tables:
        t.status = "AVAILABLE"

    await record_audit_log(db, action="DEMO_TRANSACTIONS_RESET", resource_type="restaurant", resource_id=rest_id, actor=current_user)
    await db.commit()
    return {"status": "reset_complete"}
