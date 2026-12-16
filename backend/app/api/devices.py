import secrets
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.authentication.security import (
    create_device_token,
    enforce_restaurant_scope,
    get_current_user,
    hash_password,
    record_audit_log,
    require_roles,
)
from app.database.session import get_db, utcnow
from app.models import Device, DeviceAssignment, DeviceEvent, User
from app.realtime.ws_manager import ws_manager
from app.schemas.common import DevicePairRequest, DeviceRegisterRequest, DeviceStatusEventRequest

router = APIRouter(prefix="/api/devices", tags=["Wearable Devices"])


def _serialize_device(d: Device, assignment: Optional[DeviceAssignment] = None, waiter: Optional[User] = None) -> dict:
    return {
        "id": d.id,
        "device_code": d.device_code,
        "name": d.name,
        "hardware_type": d.hardware_type,
        "firmware_version": d.firmware_version,
        "pairing_code": d.pairing_code,
        "connection_status": d.connection_status,
        "led_state": d.led_state,
        "battery_percent": d.battery_percent,
        "is_charging": d.is_charging,
        "is_active": d.is_active,
        "is_maintenance": d.is_maintenance,
        "last_heartbeat_at": d.last_heartbeat_at.isoformat() if d.last_heartbeat_at else None,
        "last_vibration": d.last_vibration,
        "last_notification": d.last_notification,
        "assigned_waiter_id": assignment.waiter_user_id if assignment else None,
        "assigned_waiter_name": waiter.full_name if waiter else None,
    }


@router.get("")
async def list_devices(current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    rest_id = enforce_restaurant_scope(current_user, None)
    devices = list((await db.execute(select(Device).where(Device.restaurant_id == rest_id))).scalars().all())
    assignments = list(
        (
            await db.execute(
                select(DeviceAssignment).where(
                    DeviceAssignment.restaurant_id == rest_id, DeviceAssignment.is_active == True  # noqa: E712
                )
            )
        )
        .scalars()
        .all()
    )
    assign_by_dev = {a.device_id: a for a in assignments}
    waiter_ids = [a.waiter_user_id for a in assignments]
    waiters_map = {}
    if waiter_ids:
        waiters = list((await db.execute(select(User).where(User.id.in_(waiter_ids)))).scalars().all())
        waiters_map = {w.id: w for w in waiters}

    return [
        _serialize_device(d, assign_by_dev.get(d.id), waiters_map.get(assign_by_dev[d.id].waiter_user_id) if d.id in assign_by_dev else None)
        for d in devices
    ]


@router.post("/register")
async def register_device(
    payload: DeviceRegisterRequest,
    current_user: User = Depends(require_roles("platform_admin", "restaurant_owner", "restaurant_manager")),
    db: AsyncSession = Depends(get_db),
):
    rest_id = enforce_restaurant_scope(current_user, None)
    existing = (await db.execute(select(Device).where(Device.device_code == payload.device_code))).scalar_one_or_none()
    if existing:
        raise HTTPException(status_code=409, detail=f"Device {payload.device_code} already registered")

    pairing_code = payload.pairing_code or f"{secrets.randbelow(9000) + 1000}"
    outlet_id = payload.outlet_id or current_user.outlet_id
    device = Device(
        restaurant_id=rest_id,
        outlet_id=outlet_id,
        device_code=payload.device_code,
        name=payload.name,
        hardware_type=payload.hardware_type,
        firmware_version=payload.firmware_version,
        pairing_code=pairing_code,
        device_secret_hash=hash_password(f"secret-{payload.device_code}"),
        connection_status="DISCONNECTED",
        led_state="OFF",
    )
    db.add(device)
    await db.flush()
    token = create_device_token(device.id, device.device_code, rest_id)
    await record_audit_log(
        db, action="DEVICE_REGISTERED", resource_type="device", resource_id=device.id, actor=current_user
    )
    await db.commit()
    return {"device": _serialize_device(device), "device_token": token}


@router.post("/pair")
async def pair_device(
    payload: DevicePairRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    rest_id = enforce_restaurant_scope(current_user, None)
    device = (
        await db.execute(
            select(Device).where(Device.device_code == payload.device_code, Device.restaurant_id == rest_id)
        )
    ).scalar_one_or_none()
    if not device:
        raise HTTPException(status_code=404, detail="Wearable device not found")
    if not device.is_active:
        raise HTTPException(status_code=403, detail="Device is disabled (lost/deactivated)")
    if device.is_maintenance:
        raise HTTPException(status_code=409, detail="Device is currently under maintenance")
    if payload.pairing_code and payload.pairing_code != device.pairing_code:
        raise HTTPException(status_code=400, detail="Invalid pairing code")

    target_waiter_id = payload.waiter_user_id or current_user.id
    if target_waiter_id != current_user.id and current_user.role not in (
        "platform_admin", "restaurant_owner", "restaurant_manager"
    ):
        raise HTTPException(status_code=403, detail="Only managers can pair a device to another waiter")

    # Deactivate previous active assignments for this device or waiter
    prev_assignments = list(
        (
            await db.execute(
                select(DeviceAssignment).where(
                    DeviceAssignment.is_active == True,  # noqa: E712
                    (DeviceAssignment.device_id == device.id) | (DeviceAssignment.waiter_user_id == target_waiter_id),
                )
            )
        )
        .scalars()
        .all()
    )
    for pa in prev_assignments:
        pa.is_active = False
        pa.unpaired_at = utcnow()

    assignment = DeviceAssignment(
        device_id=device.id,
        waiter_user_id=target_waiter_id,
        restaurant_id=rest_id,
        is_active=True,
    )
    db.add(assignment)

    device.connection_status = "CONNECTED"
    device.led_state = "GREEN"
    device.last_heartbeat_at = utcnow()
    device.last_vibration = "ONE_SHORT"

    db.add(
        DeviceEvent(
            device_id=device.id,
            restaurant_id=rest_id,
            event_type="PAIRED",
            led_state="GREEN",
            vibration_pattern="ONE_SHORT",
            battery_percent=device.battery_percent,
            payload={"waiter_user_id": target_waiter_id},
        )
    )
    await record_audit_log(
        db,
        action="DEVICE_PAIRED",
        resource_type="device",
        resource_id=device.id,
        actor=current_user,
        details={"device_code": device.device_code, "waiter_user_id": target_waiter_id},
    )
    await db.commit()

    waiter = (await db.execute(select(User).where(User.id == target_waiter_id))).scalar_one_or_none()
    serialized = _serialize_device(device, assignment, waiter)
    await ws_manager.broadcast("device", "DEVICE_PAIRED", serialized, restaurant_id=rest_id, device_code=device.device_code)
    await ws_manager.broadcast("waiter", "DEVICE_UPDATED", serialized, restaurant_id=rest_id, user_id=target_waiter_id)
    return {"device": serialized, "device_token": create_device_token(device.id, device.device_code, rest_id)}


@router.post("/{device_code}/unpair")
async def unpair_device(
    device_code: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    rest_id = enforce_restaurant_scope(current_user, None)
    device = (
        await db.execute(select(Device).where(Device.device_code == device_code, Device.restaurant_id == rest_id))
    ).scalar_one_or_none()
    if not device:
        raise HTTPException(status_code=404, detail="Device not found")

    active = list(
        (
            await db.execute(
                select(DeviceAssignment).where(DeviceAssignment.device_id == device.id, DeviceAssignment.is_active == True)  # noqa: E712
            )
        )
        .scalars()
        .all()
    )
    for a in active:
        a.is_active = False
        a.unpaired_at = utcnow()
    device.connection_status = "DISCONNECTED"
    device.led_state = "OFF"
    db.add(DeviceEvent(device_id=device.id, restaurant_id=rest_id, event_type="UNPAIRED", led_state="OFF"))
    await db.commit()
    await ws_manager.broadcast("device", "DEVICE_UNPAIRED", {"device_code": device_code}, restaurant_id=rest_id)
    return {"status": "unpaired", "device_code": device_code}


@router.post("/{device_code}/event")
async def post_device_event(
    device_code: str,
    payload: DeviceStatusEventRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    rest_id = enforce_restaurant_scope(current_user, None)
    device = (
        await db.execute(select(Device).where(Device.device_code == device_code, Device.restaurant_id == rest_id))
    ).scalar_one_or_none()
    if not device:
        raise HTTPException(status_code=404, detail="Device not found")

    if payload.connection_status is not None:
        device.connection_status = payload.connection_status
    if payload.led_state is not None:
        device.led_state = payload.led_state
    if payload.battery_percent is not None:
        device.battery_percent = max(0, min(100, payload.battery_percent))
    if payload.is_charging is not None:
        device.is_charging = payload.is_charging
    if payload.vibration_pattern is not None:
        device.last_vibration = payload.vibration_pattern

    if payload.event_type == "MAINTENANCE_TOGGLE":
        device.is_maintenance = bool(payload.payload.get("maintenance", not device.is_maintenance))
        device.connection_status = "MAINTENANCE" if device.is_maintenance else "DISCONNECTED"
    elif payload.event_type == "DISABLE_DEVICE":
        device.is_active = False
        device.connection_status = "DISABLED"
        device.led_state = "RED"
    elif payload.event_type == "ENABLE_DEVICE":
        device.is_active = True
        device.connection_status = "DISCONNECTED"
    elif payload.event_type == "TEST_NOTIFICATION":
        device.led_state = "PURPLE"
        device.last_vibration = "TWO_SHORT"
        device.last_notification = payload.payload.get("message", "Test notification from Management")

    device.last_heartbeat_at = utcnow()
    event = DeviceEvent(
        device_id=device.id,
        restaurant_id=rest_id,
        event_type=payload.event_type,
        led_state=device.led_state,
        vibration_pattern=payload.vibration_pattern or device.last_vibration,
        battery_percent=device.battery_percent,
        payload=payload.payload,
    )
    db.add(event)
    await db.commit()

    data = _serialize_device(device)
    await ws_manager.broadcast("device", payload.event_type, data, restaurant_id=rest_id, device_code=device.device_code)
    await ws_manager.broadcast("waiter", "DEVICE_UPDATED", data, restaurant_id=rest_id)
    await ws_manager.broadcast("management", "DEVICE_UPDATED", data, restaurant_id=rest_id)
    return {"device": data, "event_id": event.id}


@router.get("/{device_code}/logs")
async def get_device_logs(
    device_code: str,
    limit: int = 50,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    rest_id = enforce_restaurant_scope(current_user, None)
    device = (
        await db.execute(select(Device).where(Device.device_code == device_code, Device.restaurant_id == rest_id))
    ).scalar_one_or_none()
    if not device:
        raise HTTPException(status_code=404, detail="Device not found")
    events = list(
        (
            await db.execute(
                select(DeviceEvent)
                .where(DeviceEvent.device_id == device.id)
                .order_by(DeviceEvent.created_at.desc())
                .limit(min(limit, 200))
            )
        )
        .scalars()
        .all()
    )
    return [
        {
            "id": e.id,
            "event_type": e.event_type,
            "led_state": e.led_state,
            "vibration_pattern": e.vibration_pattern,
            "battery_percent": e.battery_percent,
            "payload": e.payload,
            "created_at": e.created_at.isoformat(),
        }
        for e in events
    ]
