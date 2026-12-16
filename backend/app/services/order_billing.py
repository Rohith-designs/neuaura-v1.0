import hashlib
import json
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models import Bill, Order, OrderItem


ORDER_STATUSES = {"NEW", "ACCEPTED", "PREPARING", "READY", "SERVED", "REJECTED", "CANCELLED"}
ITEM_STATUSES = {"NEW", "PREPARING", "READY", "SERVED", "CANCELLED", "UNAVAILABLE"}

EXCLUDED_ORDER_STATUSES = {"CANCELLED", "REJECTED"}
EXCLUDED_ITEM_STATUSES = {"CANCELLED", "UNAVAILABLE"}
TERMINAL_ITEM_STATUSES = {"SERVED", "CANCELLED", "UNAVAILABLE"}

VALID_ORDER_TRANSITIONS: dict[str, set[str]] = {
    "NEW": {"ACCEPTED", "PREPARING", "REJECTED", "CANCELLED"},
    "ACCEPTED": {"PREPARING", "READY", "REJECTED", "CANCELLED"},
    "PREPARING": {"READY", "REJECTED", "CANCELLED"},
    "READY": {"SERVED", "CANCELLED"},
    "SERVED": set(),
    "REJECTED": set(),
    "CANCELLED": set(),
}

VALID_ITEM_TRANSITIONS: dict[str, set[str]] = {
    "NEW": {"PREPARING", "READY", "CANCELLED", "UNAVAILABLE"},
    "PREPARING": {"READY", "CANCELLED", "UNAVAILABLE"},
    "READY": {"PREPARING", "SERVED", "CANCELLED", "UNAVAILABLE"},
    "SERVED": set(),
    "CANCELLED": set(),
    "UNAVAILABLE": set(),
}


def is_order_billable(order: Order) -> bool:
    return order.status not in EXCLUDED_ORDER_STATUSES


def is_item_billable(item: OrderItem) -> bool:
    return item.prep_status not in EXCLUDED_ITEM_STATUSES


def compute_order_subtotal_paise(order: Order) -> int:
    """Single source of truth for an order's billable subtotal in integer paise."""
    if not is_order_billable(order):
        return 0
    return sum(int(it.line_total_paise) for it in order.items if is_item_billable(it))


def collect_session_billable_lines(orders: list[Order]) -> tuple[list[dict], int]:
    """Centralized billable line extraction across all non-rejected/non-cancelled orders."""
    lines: list[dict] = []
    subtotal_paise = 0
    for order in sorted(orders, key=lambda o: (o.round_number, o.created_at)):
        if not is_order_billable(order):
            continue
        for it in order.items:
            if not is_item_billable(it):
                continue
            subtotal_paise += int(it.line_total_paise)
            lines.append(
                {
                    "order_id": order.id,
                    "order_item_id": it.id,
                    "item_name": it.item_name,
                    "quantity": it.quantity,
                    "unit_price_paise": it.unit_price_paise,
                    "line_total_paise": it.line_total_paise,
                    "customizations": list(it.customizations or []),
                }
            )
    return lines, subtotal_paise


def compute_billable_fingerprint(orders: list[Order]) -> str:
    """Deterministic SHA-256 fingerprint of all billable order items in a session."""
    canonical = []
    for order in sorted(orders, key=lambda o: (o.round_number, o.id)):
        if not is_order_billable(order):
            continue
        billable_items = [
            {
                "id": it.id,
                "menu_item_id": it.menu_item_id,
                "quantity": it.quantity,
                "unit_price_paise": it.unit_price_paise,
                "line_total_paise": it.line_total_paise,
                "customizations": list(it.customizations or []),
                "prep_status": it.prep_status,
            }
            for it in sorted(order.items, key=lambda x: x.id)
            if is_item_billable(it)
        ]
        if billable_items:
            canonical.append(
                {
                    "order_id": order.id,
                    "round_number": order.round_number,
                    "items": billable_items,
                }
            )
    raw = json.dumps(canonical, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def compute_order_payload_hash(
    *,
    session_id: str,
    items: list[dict],
    special_instructions: str = "",
    priority: str = "NORMAL",
) -> str:
    canonical_items = [
        {
            "menu_item_id": str(it["menu_item_id"]),
            "variant_name": it.get("variant_name") or None,
            "quantity": int(it["quantity"]),
            "customizations": sorted(str(c) for c in (it.get("customizations") or [])),
            "notes": str(it.get("notes") or "").strip(),
        }
        for it in items
    ]
    payload = {
        "session_id": session_id,
        "items": canonical_items,
        "special_instructions": (special_instructions or "").strip(),
        "priority": (priority or "NORMAL").upper(),
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


async def load_session_orders(db: AsyncSession, session_id: str) -> list[Order]:
    return list(
        (
            await db.execute(
                select(Order)
                .where(Order.session_id == session_id)
                .options(selectinload(Order.items))
                .order_by(Order.round_number)
            )
        )
        .scalars()
        .all()
    )


async def sync_session_bill_staleness(
    db: AsyncSession,
    session_id: str,
    *,
    reason: str = "Billable orders changed after bill generation",
) -> Optional[Bill]:
    """Mark an existing session bill stale if live billable orders no longer match its fingerprint."""
    bill = (await db.execute(select(Bill).where(Bill.session_id == session_id))).scalar_one_or_none()
    if not bill:
        return None
    orders = await load_session_orders(db, session_id)
    current_fp = compute_billable_fingerprint(orders)
    if bill.orders_fingerprint != current_fp:
        bill.is_stale = True
        bill.stale_reason = reason
    return bill
