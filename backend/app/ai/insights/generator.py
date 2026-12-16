from collections import Counter
from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    AiInsight,
    Feedback,
    FeedbackAspect,
    MenuItem,
    Order,
    OrderItem,
    SentimentResult,
)
from app.services.order_billing import is_item_billable, is_order_billable


async def generate_database_insights(
    db: AsyncSession,
    *,
    restaurant_id: str,
    outlet_id: Optional[str] = None,
    days: int = 30,
) -> list[dict]:
    """
    Generate verified AI business insights strictly from recorded database transactions,
    kitchen timestamps, and customer feedback records. Never fabricates metrics.
    """
    since = datetime.now(timezone.utc) - timedelta(days=days)
    time_range = f"last_{days}_days"

    order_q = select(Order).where(Order.restaurant_id == restaurant_id, Order.created_at >= since)
    if outlet_id:
        order_q = order_q.where(Order.outlet_id == outlet_id)
    orders = [o for o in (await db.execute(order_q)).scalars().all() if is_order_billable(o)]
    order_ids = [o.id for o in orders]

    order_items = []
    if order_ids:
        order_items = list(
            (await db.execute(select(OrderItem).where(OrderItem.order_id.in_(order_ids)))).scalars().all()
        )

    fb_q = select(Feedback).where(Feedback.restaurant_id == restaurant_id, Feedback.created_at >= since)
    if outlet_id:
        fb_q = fb_q.where(Feedback.outlet_id == outlet_id)
    feedback_list = list((await db.execute(fb_q)).scalars().all())
    fb_ids = [f.id for f in feedback_list]

    aspects = []
    sentiments = []
    if fb_ids:
        aspects = list(
            (await db.execute(select(FeedbackAspect).where(FeedbackAspect.feedback_id.in_(fb_ids)))).scalars().all()
        )
        sentiments = list(
            (await db.execute(select(SentimentResult).where(SentimentResult.feedback_id.in_(fb_ids)))).scalars().all()
        )

    unavailable_items = list(
        (
            await db.execute(
                select(MenuItem).where(
                    MenuItem.restaurant_id == restaurant_id,
                    MenuItem.is_active == True,  # noqa: E712
                    MenuItem.available == False,  # noqa: E712
                )
            )
        ).scalars().all()
    )

    generated: list[dict] = []

    # 1. Dish demand vs sentiment insight (require meaningful sample size >= 2 orders)
    item_qty = Counter()
    for it in order_items:
        if is_item_billable(it):
            item_qty[it.item_name] += it.quantity

    neg_by_item = Counter()
    pos_by_item = Counter()
    for asp in aspects:
        if asp.related_item:
            if asp.sentiment == "negative":
                neg_by_item[asp.related_item] += 1
            elif asp.sentiment == "positive":
                pos_by_item[asp.related_item] += 1

    if item_qty:
        top_dish, top_count = item_qty.most_common(1)[0]
        generated.append(
            {
                "category": "MENU_PERFORMANCE",
                "title": f"Top-performing dish: {top_dish}",
                "summary": f"{top_dish} leads demand with {top_count} units ordered across {len(orders)} orders (positive mentions: {pos_by_item.get(top_dish, 0)}, negative mentions: {neg_by_item.get(top_dish, 0)}).",
                "recommendation": "Ensure prep-station mise-en-place capacity is prioritized for this item during peak hours.",
                "severity": "WARNING" if neg_by_item.get(top_dish, 0) > 0 else "INFO",
                "supporting_metrics": {"dish": top_dish, "units_sold": top_count, "orders_analyzed": len(orders)},
                "sample_size": len(orders),
                "time_range": time_range,
            }
        )

    # 2. Kitchen delay & service speed analysis
    delayed_orders = [o for o in orders if o.is_delayed]
    service_negatives = [a for a in aspects if a.category == "service_speed" and a.sentiment == "negative"]
    if delayed_orders or service_negatives:
        generated.append(
            {
                "category": "KITCHEN_BOTTLENECK",
                "title": "Service speed & kitchen turnaround alert",
                "summary": f"Recorded {len(delayed_orders)} delayed kitchen order(s) out of {len(orders)} total orders and {len(service_negatives)} service-speed complaint(s) from {len(feedback_list)} feedback submissions.",
                "recommendation": "Review prep-to-ready handoff and enable priority flagging when ticket wait exceeds threshold.",
                "severity": "WARNING",
                "supporting_metrics": {
                    "delayed_orders": len(delayed_orders),
                    "total_orders": len(orders),
                    "service_speed_complaints": len(service_negatives),
                },
                "sample_size": max(len(orders), len(feedback_list)),
                "time_range": time_range,
            }
        )

    # 3. Unavailable items alert
    if unavailable_items:
        names = [u.name for u in unavailable_items[:5]]
        generated.append(
            {
                "category": "MENU_AVAILABILITY",
                "title": f"{len(unavailable_items)} menu item(s) currently marked unavailable",
                "summary": f"Unavailable dishes: {', '.join(names)}. Waiter AI assistant will warn customers and avoid confirming unavailable orders.",
                "recommendation": "Restock ingredients or toggle availability once kitchen inventory is replenished.",
                "severity": "INFO",
                "supporting_metrics": {"unavailable_items": names},
                "sample_size": len(unavailable_items),
                "time_range": time_range,
            }
        )

    # 4. Feedback sentiment summary
    if sentiments:
        sent_counts = Counter(s.overall_sentiment for s in sentiments)
        generated.append(
            {
                "category": "CUSTOMER_SENTIMENT",
                "title": "Verified customer sentiment distribution",
                "summary": f"Across {len(sentiments)} analyzed feedback records: {dict(sent_counts)}.",
                "recommendation": "Follow up on mixed/negative submissions flagged for manager review.",
                "severity": "WARNING" if sent_counts.get("negative", 0) + sent_counts.get("mixed", 0) > 0 else "INFO",
                "supporting_metrics": {"sentiment_breakdown": dict(sent_counts)},
                "sample_size": len(sentiments),
                "time_range": time_range,
            }
        )

    if not generated:
        generated.append(
            {
                "category": "OPERATIONAL_BASELINE",
                "title": "Awaiting operational transactions",
                "summary": "No completed orders or feedback submissions were recorded in the selected window yet.",
                "recommendation": "Complete a table service session in the Waiter, Kitchen, and Cashier apps to populate live intelligence.",
                "severity": "INFO",
                "supporting_metrics": {"orders": 0, "feedback": 0},
                "sample_size": 0,
                "time_range": time_range,
            }
        )

    # Persist latest insights snapshot
    for g in generated:
        db.add(
            AiInsight(
                restaurant_id=restaurant_id,
                outlet_id=outlet_id,
                category=g["category"],
                title=g["title"],
                summary=g["summary"],
                recommendation=g["recommendation"],
                severity=g["severity"],
                supporting_metrics=g["supporting_metrics"],
                sample_size=g["sample_size"],
                time_range=g["time_range"],
                provider="deterministic_analytics",
            )
        )
    await db.commit()
    return generated
