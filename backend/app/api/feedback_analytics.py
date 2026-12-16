import base64
import csv
import io
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from typing import Optional

import qrcode
import httpx
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.ai.sentiment.voice_review import review
from app.models.entities import FeedbackScoring
from app.ai.insights.generator import generate_database_insights
from app.ai.sentiment.analyzer import analyze_feedback_sentiment
from app.ai.translation.provider import detect_language, translate_text
from app.authentication.security import enforce_restaurant_scope, get_current_user, require_roles
from app.config import get_settings
from app.database.session import ensure_utc, get_db, iso_utc, utcnow
from app.models import (
    AudioProcessingEvent,
    Bill,
    Device,
    DeviceEvent,
    Feedback,
    FeedbackAspect,
    KitchenTicket,
    MenuCategory,
    MenuItem,
    Order,
    OrderItem,
    Payment,
    Restaurant,
    RestaurantTable,
    SentimentResult,
    ServiceRequest,
    ServiceSession,
    User,
)
from app.realtime.ws_manager import ws_manager
from app.schemas.common import FeedbackSubmitRequest, SentimentOverrideRequest

router = APIRouter(prefix="/api", tags=["Feedback, Sentiment & Analytics"])
settings = get_settings()


async def _persist_feedback(
    db: AsyncSession,
    *,
    restaurant_id: str,
    outlet_id: str,
    session_id: str,
    order_id: Optional[str],
    capture_method: str,
    language: str,
    original_text: str,
    rating: Optional[int],
    category: str,
    skipped: bool,
) -> dict:
    analysis = (
        await analyze_feedback_sentiment(
            db,
            restaurant_id=restaurant_id,
            session_id=session_id,
            original_text=original_text,
            language=language,
            rating=rating,
        )
        if not skipped
        else {
            "language": language,
            "translated_text": "",
            "overall_sentiment": "neutral",
            "aspects": [],
            "requires_manager_review": False,
            "measured_kitchen_delay_detected": False,
            "provider": "skipped",
        }
    )

    english_text = analysis["translated_text"].strip() if not skipped else ""
    scoring = review(english_text or original_text, category, rating) if not skipped else review("")
    if scoring["source"] == "customer" and rating is None:
        rating = scoring["score"]
    if category == "auto":
        detected = scoring["ratings"]
        category = detected[0]["category"] if len(detected)==1 else "overall_experience"
    if scoring["ratings"]:
        prior_by_cat = {a["category"]: a for a in analysis["aspects"]}
        aspects = list(analysis["aspects"])
        for row in scoring["ratings"]:
            cat, score = row["category"], row["score"]
            existing = prior_by_cat.get(cat)
            if not existing:
                aspects.append(
                    dict(
                        category=cat,
                        supporting_text=row["evidence"],
                        related_item=None,
                        sentiment="positive" if score >= 4 else "negative" if score <= 2 else "neutral",
                    )
                )
        analysis["aspects"] = aspects
        labels = {a["sentiment"] for a in aspects}
        neg_labels = labels & {"negative", "needs_improvement"}
        mixed = "mixed" in labels or (bool(neg_labels) and "positive" in labels)
        analysis["overall_sentiment"] = (
            "mixed" if mixed else "negative" if neg_labels else "positive" if "positive" in labels else "neutral"
        )
        analysis["requires_manager_review"] = mixed or bool(neg_labels)

    fb = Feedback(
        restaurant_id=restaurant_id,
        outlet_id=outlet_id,
        session_id=session_id,
        order_id=order_id,
        capture_method=capture_method,
        language=analysis["language"],
        original_text=original_text,
        translated_text=analysis["translated_text"],
        rating=rating,
        category=category,
        skipped=skipped,
        menu_item_refs=[a["related_item"] for a in analysis["aspects"] if a.get("related_item")],
    )
    db.add(fb)
    await db.flush()

    db.add(FeedbackScoring(feedback_id=fb.id, data=scoring))
    for asp in analysis["aspects"]:
        db.add(
            FeedbackAspect(
                feedback_id=fb.id,
                category=asp["category"],
                sentiment=asp["sentiment"],
                related_item=asp.get("related_item"),
                supporting_text=asp.get("supporting_text", ""),
            )
        )

    sent_res = SentimentResult(
        feedback_id=fb.id,
        overall_sentiment=analysis["overall_sentiment"],
        requires_manager_review=analysis["requires_manager_review"],
        measured_kitchen_delay_detected=analysis["measured_kitchen_delay_detected"],
        provider=analysis["provider"],
    )
    db.add(sent_res)
    await db.commit()

    rating_source = (
        "customer"
        if (scoring.get("source") == "customer" or (rating is not None and capture_method == "QR"))
        else ("manual" if rating is not None else ("estimated" if scoring.get("source") == "estimated" else "unrated"))
    )

    payload = {
        "id": fb.id,
        "session_id": fb.session_id,
        "capture_method": fb.capture_method,
        "language": fb.language,
        "original_text": fb.original_text,
        "translated_text": fb.translated_text,
        "translation_error": analysis.get("translation_error"),
        "rating": fb.rating,
        "rating_source": rating_source,
        "scoring": scoring,
        "skipped": fb.skipped,
        "overall_sentiment": sent_res.overall_sentiment,
        "requires_manager_review": sent_res.requires_manager_review,
        "measured_kitchen_delay_detected": sent_res.measured_kitchen_delay_detected,
        "aspects": analysis["aspects"],
        "created_at": iso_utc(fb.created_at),
    }
    await ws_manager.broadcast("management", "FEEDBACK_SUBMITTED", payload, restaurant_id=restaurant_id)
    return payload


@router.post("/feedback")
async def submit_feedback(
    payload: FeedbackSubmitRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    rest_id = enforce_restaurant_scope(current_user, None)
    if not payload.session_id:
        raise HTTPException(status_code=400, detail="session_id is required")
    sess = (
        await db.execute(
            select(ServiceSession).where(ServiceSession.id == payload.session_id, ServiceSession.restaurant_id == rest_id)
        )
    ).scalar_one_or_none()
    if not sess:
        raise HTTPException(status_code=404, detail="Service session not found")

    return await _persist_feedback(
        db,
        restaurant_id=rest_id,
        outlet_id=sess.outlet_id,
        session_id=sess.id,
        order_id=payload.order_id,
        capture_method=payload.capture_method,
        language=payload.language,
        original_text=payload.original_text,
        rating=payload.rating,
        category=payload.category,
        skipped=payload.skipped,
    )


@router.post("/feedback/score-preview")
async def score_preview(payload: FeedbackSubmitRequest, user: User = Depends(get_current_user)):
    if not payload.original_text.strip():
        return review("", payload.category, payload.rating)
    language = detect_language(payload.original_text) if payload.language == "auto" else payload.language
    try:
        translated = await translate_text(
            payload.original_text,
            source_language=language,
            target_language="en",
        )
        analysis_text = translated["translated_text"].strip() or payload.original_text
    except (httpx.HTTPError, RuntimeError, ValueError):
        analysis_text = payload.original_text
    return review(analysis_text, payload.category, payload.rating)


@router.post("/feedback/analyze")
async def analyze_feedback_preview(
    payload: dict,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    rest_id = enforce_restaurant_scope(current_user, None)
    return await analyze_feedback_sentiment(
        db,
        restaurant_id=rest_id,
        session_id=payload.get("session_id"),
        original_text=payload.get("text", ""),
        language=payload.get("language", "auto"),
        rating=payload.get("rating"),
    )


@router.get("/feedback/qr/{session_id}")
async def generate_feedback_qr(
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

    feedback_url = f"{settings.FRONTEND_URL}/feedback/public/{sess.feedback_token}"
    qr_img = qrcode.make(feedback_url)
    buf = io.BytesIO()
    qr_img.save(buf, format="PNG")
    qr_b64 = base64.b64encode(buf.getvalue()).decode("ascii")
    return {
        "session_id": sess.id,
        "feedback_token": sess.feedback_token,
        "feedback_url": feedback_url,
        "qr_image_base64": f"data:image/png;base64,{qr_b64}",
        "expires_at": sess.feedback_token_expires_at.isoformat() if sess.feedback_token_expires_at else None,
    }


@router.get("/feedback/public/{token}")
async def get_public_feedback_context(token: str, db: AsyncSession = Depends(get_db)):
    sess = (await db.execute(select(ServiceSession).where(ServiceSession.feedback_token == token))).scalar_one_or_none()
    if not sess:
        raise HTTPException(status_code=404, detail="Invalid or expired feedback link")
    if sess.feedback_token_expires_at and sess.feedback_token_expires_at.replace(tzinfo=timezone.utc) < utcnow():
        raise HTTPException(status_code=410, detail="Feedback link has expired")
    rest = (await db.execute(select(Restaurant).where(Restaurant.id == sess.restaurant_id))).scalar_one()
    table = (await db.execute(select(RestaurantTable).where(RestaurantTable.id == sess.table_id))).scalar_one()
    return {
        "restaurant_name": rest.name,
        "table_number": table.table_number,
        "session_id": sess.id,
        "session_status": sess.status,
    }


@router.post("/feedback/public/{token}")
async def submit_public_feedback(token: str, payload: FeedbackSubmitRequest, db: AsyncSession = Depends(get_db)):
    sess = (await db.execute(select(ServiceSession).where(ServiceSession.feedback_token == token))).scalar_one_or_none()
    if not sess:
        raise HTTPException(status_code=404, detail="Invalid feedback token")
    if sess.feedback_token_expires_at and sess.feedback_token_expires_at.replace(tzinfo=timezone.utc) < utcnow():
        raise HTTPException(status_code=410, detail="Feedback link has expired")

    return await _persist_feedback(
        db,
        restaurant_id=sess.restaurant_id,
        outlet_id=sess.outlet_id,
        session_id=sess.id,
        order_id=payload.order_id,
        capture_method="QR",
        language=payload.language,
        original_text=payload.original_text,
        rating=payload.rating,
        category=payload.category,
        skipped=payload.skipped,
    )


@router.get("/feedback")
async def list_feedback(
    outlet_id: Optional[str] = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    rest_id = enforce_restaurant_scope(current_user, None)
    stmt = (
        select(Feedback)
        .where(Feedback.restaurant_id == rest_id)
        .options(selectinload(Feedback.scoring), selectinload(Feedback.aspects), selectinload(Feedback.sentiment_result))
        .order_by(Feedback.created_at.desc())
    )
    if outlet_id:
        stmt = stmt.where(Feedback.outlet_id == outlet_id)
    fbs = list((await db.execute(stmt)).scalars().all())
    out = []
    for f in fbs:
        scoring_data = f.scoring.data if f.scoring else None
        if f.rating is not None:
            rating_source = "customer" if (f.capture_method == "QR" or (scoring_data and scoring_data.get("source") == "customer")) else "manual"
        elif scoring_data and scoring_data.get("source") == "estimated" and scoring_data.get("score") is not None:
            rating_source = "estimated"
        else:
            rating_source = "unrated"
        out.append(
            {
                "id": f.id,
                "outlet_id": f.outlet_id,
                "session_id": f.session_id,
                "capture_method": f.capture_method,
                "language": f.language,
                "original_text": f.original_text,
                "translated_text": f.translated_text,
                "rating": f.rating,
                "rating_source": rating_source,
                "scoring": scoring_data,
                "category": f.category,
                "skipped": f.skipped,
                "overall_sentiment": (
                    f.sentiment_result.manager_override_sentiment or f.sentiment_result.overall_sentiment
                    if f.sentiment_result
                    else "neutral"
                ),
                "requires_manager_review": f.sentiment_result.requires_manager_review if f.sentiment_result else False,
                "manager_reviewed": f.sentiment_result.manager_reviewed if f.sentiment_result else False,
                "measured_kitchen_delay_detected": (
                    f.sentiment_result.measured_kitchen_delay_detected if f.sentiment_result else False
                ),
                "aspects": [
                    {
                        "category": a.category,
                        "sentiment": a.sentiment,
                        "related_item": a.related_item,
                        "supporting_text": a.supporting_text,
                    }
                    for a in f.aspects
                ],
                "created_at": iso_utc(f.created_at),
            }
        )
    return out


@router.patch("/feedback/{feedback_id}/override-sentiment")
async def override_feedback_sentiment(
    feedback_id: str,
    payload: SentimentOverrideRequest,
    current_user: User = Depends(require_roles("platform_admin", "restaurant_owner", "restaurant_manager")),
    db: AsyncSession = Depends(get_db),
):
    sent = (await db.execute(select(SentimentResult).where(SentimentResult.feedback_id == feedback_id))).scalar_one_or_none()
    if not sent:
        raise HTTPException(status_code=404, detail="Sentiment record not found")
    sent.manager_override_sentiment = payload.overall_sentiment.lower()
    sent.manager_reviewed = True
    sent.requires_manager_review = False
    await db.commit()
    return {"status": "updated", "overall_sentiment": sent.manager_override_sentiment}


# ---------------------------------------------------------------------------
# Analytics Endpoints (Strict Single-Table Aggregation, Zero Double Counting)
# ---------------------------------------------------------------------------

def _window_start(days: int) -> datetime:
    return datetime.now(timezone.utc) - timedelta(days=days)


def _as_utc(dt: datetime) -> datetime:
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt


from app.services.order_billing import compute_order_subtotal_paise, is_item_billable, is_order_billable


def _compute_order_timings(orders: list[Order]) -> dict:
    accept_mins = [
        max(0.0, (ensure_utc(o.accepted_at) - ensure_utc(o.created_at)).total_seconds() / 60.0)
        for o in orders
        if o.accepted_at and o.created_at
    ]
    prep_mins = []
    for o in orders:
        start_prep = o.accepted_at or o.preparing_at
        if o.ready_at and start_prep:
            prep_mins.append(max(0.0, (ensure_utc(o.ready_at) - ensure_utc(start_prep)).total_seconds() / 60.0))
    serve_mins = [
        max(0.0, (ensure_utc(o.served_at) - ensure_utc(o.ready_at)).total_seconds() / 60.0)
        for o in orders
        if o.served_at and o.ready_at
    ]
    fulfillment_mins = [
        max(0.0, (ensure_utc(o.served_at) - ensure_utc(o.created_at)).total_seconds() / 60.0)
        for o in orders
        if o.served_at and o.created_at
    ]
    return {
        "order_acceptance_time_minutes": round(sum(accept_mins) / len(accept_mins), 2) if accept_mins else 0.0,
        "kitchen_preparation_time_minutes": round(sum(prep_mins) / len(prep_mins), 2) if prep_mins else 0.0,
        "serving_time_minutes": round(sum(serve_mins) / len(serve_mins), 2) if serve_mins else 0.0,
        "total_fulfillment_time_minutes": round(sum(fulfillment_mins) / len(fulfillment_mins), 2) if fulfillment_mins else 0.0,
        "sample_sizes": {
            "accepted": len(accept_mins),
            "prepared": len(prep_mins),
            "served": len(serve_mins),
            "fulfilled": len(fulfillment_mins),
        },
    }


@router.get("/analytics/overview")
async def analytics_overview(
    days: int = 1,
    outlet_id: Optional[str] = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    rest_id = enforce_restaurant_scope(current_user, None)
    since = _window_start(days)

    sess_q = select(ServiceSession).where(ServiceSession.restaurant_id == rest_id)
    order_q = select(Order).where(Order.restaurant_id == rest_id, Order.created_at >= since).options(selectinload(Order.items))
    ticket_q = select(KitchenTicket).where(KitchenTicket.restaurant_id == rest_id, KitchenTicket.created_at >= since)
    bill_q = select(Bill).where(Bill.restaurant_id == rest_id, Bill.created_at >= since)
    pay_q = select(Payment).where(Payment.restaurant_id == rest_id, Payment.created_at >= since)
    fb_q = select(Feedback).where(Feedback.restaurant_id == rest_id, Feedback.created_at >= since).options(selectinload(Feedback.sentiment_result))
    table_q = select(RestaurantTable).where(RestaurantTable.restaurant_id == rest_id, RestaurantTable.is_active == True)  # noqa: E712
    dev_q = select(Device).where(Device.restaurant_id == rest_id)
    waiter_q = select(User).where(User.restaurant_id == rest_id, User.role == "waiter", User.is_active == True)  # noqa: E712

    if outlet_id:
        sess_q = sess_q.where(ServiceSession.outlet_id == outlet_id)
        order_q = order_q.where(Order.outlet_id == outlet_id)
        ticket_q = ticket_q.where(KitchenTicket.outlet_id == outlet_id)
        bill_q = bill_q.where(Bill.outlet_id == outlet_id)
        pay_q = pay_q.where(Payment.outlet_id == outlet_id)
        fb_q = fb_q.where(Feedback.outlet_id == outlet_id)
        table_q = table_q.where(RestaurantTable.outlet_id == outlet_id)
        dev_q = dev_q.where(Device.outlet_id == outlet_id)
        waiter_q = waiter_q.where(User.outlet_id == outlet_id)

    sessions = list((await db.execute(sess_q)).scalars().all())
    orders = list((await db.execute(order_q)).scalars().all())
    tickets = list((await db.execute(ticket_q)).scalars().all())
    bills = list((await db.execute(bill_q)).scalars().all())
    payments = list((await db.execute(pay_q)).scalars().all())
    feedbacks = list((await db.execute(fb_q)).scalars().all())
    tables = list((await db.execute(table_q)).scalars().all())
    devices = list((await db.execute(dev_q)).scalars().all())
    users = list((await db.execute(waiter_q)).scalars().all())

    settled_payments = [p for p in payments if p.status == "SUCCEEDED"]
    settled_sales_paise = sum(p.amount_paise for p in settled_payments)
    pending_balance_paise = sum(b.remaining_paise for b in bills)

    closed_sessions = [s for s in sessions if s.status == "CLOSED" and _as_utc(s.created_at) >= since]
    active_sessions = [s for s in sessions if s.status == "ACTIVE"]
    customers_served = sum(s.customer_count for s in closed_sessions) or sum(s.customer_count for s in active_sessions)

    valid_orders = [o for o in orders if is_order_billable(o)]
    avg_order_value_paise = (sum(compute_order_subtotal_paise(o) for o in valid_orders) // len(valid_orders)) if valid_orders else 0

    timings = _compute_order_timings(valid_orders)
    avg_prep_minutes = round(timings["kitchen_preparation_time_minutes"], 1)

    service_durations = [
        (ensure_utc(s.ended_at) - ensure_utc(s.started_at)).total_seconds() / 60.0
        for s in closed_sessions
        if s.ended_at and s.started_at
    ]
    avg_service_minutes = round(sum(service_durations) / len(service_durations), 1) if service_durations else 0.0

    dish_counts = Counter()
    for o in valid_orders:
        for it in o.items:
            if is_item_billable(it):
                dish_counts[it.item_name] += it.quantity

    sentiment_dist = Counter()
    pending_review_count = 0
    for f in feedbacks:
        if not f.skipped and f.sentiment_result:
            eff = f.sentiment_result.manager_override_sentiment or f.sentiment_result.overall_sentiment
            sentiment_dist[eff] += 1
            if f.sentiment_result.requires_manager_review and not f.sentiment_result.manager_reviewed:
                pending_review_count += 1

    connected_devices = sum(1 for d in devices if d.connection_status in ("CONNECTED", "RECORDING", "TRANSMITTING", "PROCESSING"))

    return {
        "settled_sales_paise": settled_sales_paise,
        "total_orders": len(valid_orders),
        "kitchen_tickets_count": len(tickets),
        "active_tables": sum(1 for t in tables if t.status != "AVAILABLE"),
        "total_tables": len(tables),
        "closed_visits": len(closed_sessions),
        "active_visits": len(active_sessions),
        "customers_served": customers_served,
        "average_order_value_paise": avg_order_value_paise,
        "active_waiters": len(users),
        "connected_wearables": connected_devices,
        "total_wearables": len(devices),
        "avg_prep_time_minutes": avg_prep_minutes,
        "timings": timings,
        "avg_service_duration_minutes": avg_service_minutes,
        "pending_balance_paise": pending_balance_paise,
        "unique_payment_records": len(settled_payments),
        "delayed_orders_count": sum(1 for o in valid_orders if o.is_delayed),
        "feedback_distribution": dict(sentiment_dist),
        "mixed_feedback_count": sentiment_dist.get("mixed", 0),
        "pending_review_count": pending_review_count,
        "popular_dishes": [{"item_name": name, "quantity": qty} for name, qty in dish_counts.most_common(10)],
    }


@router.get("/analytics/sales")
async def analytics_sales(
    days: int = 30,
    outlet_id: Optional[str] = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    rest_id = enforce_restaurant_scope(current_user, None)
    since = _window_start(days)
    pay_q = select(Payment).where(Payment.restaurant_id == rest_id, Payment.created_at >= since, Payment.status == "SUCCEEDED")
    bill_q = select(Bill).where(Bill.restaurant_id == rest_id, Bill.created_at >= since)
    order_q = select(Order).where(Order.restaurant_id == rest_id, Order.created_at >= since).options(selectinload(Order.items))
    if outlet_id:
        pay_q = pay_q.where(Payment.outlet_id == outlet_id)
        bill_q = bill_q.where(Bill.outlet_id == outlet_id)
        order_q = order_q.where(Order.outlet_id == outlet_id)

    payments = list((await db.execute(pay_q)).scalars().all())
    bills = list((await db.execute(bill_q)).scalars().all())
    orders = list((await db.execute(order_q)).scalars().all())
    menu_items = list((await db.execute(select(MenuItem).where(MenuItem.restaurant_id == rest_id))).scalars().all())
    cats = list((await db.execute(select(MenuCategory).where(MenuCategory.restaurant_id == rest_id))).scalars().all())
    cat_map = {c.id: c.name for c in cats}
    item_cat = {m.id: cat_map.get(m.category_id, "Other") for m in menu_items}

    by_method = Counter()
    by_day = defaultdict(int)
    for p in payments:
        by_method[p.method] += p.amount_paise
        by_day[p.created_at.strftime("%Y-%m-%d")] += p.amount_paise

    rev_by_cat = defaultdict(int)
    rev_by_dish = defaultdict(int)
    peak_hours = Counter()
    for o in orders:
        if not is_order_billable(o):
            continue
        peak_hours[o.created_at.strftime("%H:00")] += 1
        for it in o.items:
            if is_item_billable(it):
                rev_by_cat[item_cat.get(it.menu_item_id, "Other")] += it.line_total_paise
                rev_by_dish[it.item_name] += it.line_total_paise

    return {
        "total_settled_paise": sum(p.amount_paise for p in payments),
        "total_billed_paise": sum(b.total_paise for b in bills),
        "total_outstanding_paise": sum(b.remaining_paise for b in bills),
        "average_bill_paise": (sum(b.total_paise for b in bills) // len(bills)) if bills else 0,
        "total_discounts_paise": sum(b.discount_paise for b in bills),
        "payment_methods": [{"method": k, "amount_paise": v} for k, v in by_method.items()],
        "daily_trend": [{"date": k, "sales_paise": v} for k, v in sorted(by_day.items())],
        "revenue_by_category": [{"category": k, "revenue_paise": v} for k, v in rev_by_cat.items()],
        "revenue_by_dish": [
            {"dish": k, "revenue_paise": v} for k, v in sorted(rev_by_dish.items(), key=lambda x: x[1], reverse=True)[:10]
        ],
        "peak_hours": [{"hour": k, "orders": v} for k, v in sorted(peak_hours.items())],
    }


@router.get("/analytics/menu")
async def analytics_menu(
    days: int = 30,
    outlet_id: Optional[str] = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    rest_id = enforce_restaurant_scope(current_user, None)
    since = _window_start(days)
    order_q = select(Order).where(Order.restaurant_id == rest_id, Order.created_at >= since).options(selectinload(Order.items))
    if outlet_id:
        order_q = order_q.where(Order.outlet_id == outlet_id)
    orders = list((await db.execute(order_q)).scalars().all())
    menu_items = list((await db.execute(select(MenuItem).where(MenuItem.restaurant_id == rest_id))).scalars().all())
    qty_by_item = Counter()
    cust_counts = Counter()
    for o in orders:
        if not is_order_billable(o):
            continue
        for it in o.items:
            if is_item_billable(it):
                qty_by_item[it.item_name] += it.quantity
                for c in it.customizations:
                    cust_counts[c] += 1

    unavailable = [m.name for m in menu_items if not m.available]
    return {
        "best_selling": [{"item_name": k, "quantity": v} for k, v in qty_by_item.most_common(10)],
        "popular_customizations": [{"name": k, "count": v} for k, v in cust_counts.most_common(10)],
        "unavailable_items": unavailable,
    }


@router.get("/analytics/service")
async def analytics_service(
    days: int = 30,
    outlet_id: Optional[str] = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    rest_id = enforce_restaurant_scope(current_user, None)
    since = _window_start(days)
    order_q = select(Order).where(Order.restaurant_id == rest_id, Order.created_at >= since)
    req_q = select(ServiceRequest).where(ServiceRequest.restaurant_id == rest_id, ServiceRequest.created_at >= since)
    if outlet_id:
        order_q = order_q.where(Order.outlet_id == outlet_id)
        req_q = req_q.where(ServiceRequest.outlet_id == outlet_id)
    orders = list((await db.execute(order_q)).scalars().all())
    reqs = list((await db.execute(req_q)).scalars().all())

    timings = _compute_order_timings(orders)
    req_mins = [
        max(0.0, (ensure_utc(r.completed_at) - ensure_utc(r.created_at)).total_seconds() / 60.0)
        for r in reqs
        if r.completed_at and r.created_at
    ]

    return {
        "avg_accept_minutes": timings["order_acceptance_time_minutes"],
        "avg_prep_minutes": timings["kitchen_preparation_time_minutes"],
        "avg_ready_to_served_minutes": timings["serving_time_minutes"],
        "avg_total_fulfillment_minutes": timings["total_fulfillment_time_minutes"],
        "timing_definitions": {
            "order_acceptance_time": "Order creation to kitchen acceptance",
            "kitchen_preparation_time": "Kitchen acceptance to food readiness",
            "serving_time": "Food readiness to served",
            "total_order_fulfillment_time": "Order creation to served",
        },
        "timing_sample_sizes": timings["sample_sizes"],
        "delayed_orders": sum(1 for o in orders if o.is_delayed),
        "rejected_orders": sum(1 for o in orders if o.status == "REJECTED"),
        "cancelled_orders": sum(1 for o in orders if o.status == "CANCELLED"),
        "corrected_orders": sum(1 for o in orders if o.was_corrected),
        "avg_service_request_minutes": round(sum(req_mins) / len(req_mins), 2) if req_mins else 0.0,
    }


@router.get("/analytics/feedback")
async def analytics_feedback(
    days: int = 30,
    outlet_id: Optional[str] = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    rest_id = enforce_restaurant_scope(current_user, None)
    since = _window_start(days)
    fb_q = (
        select(Feedback)
        .where(Feedback.restaurant_id == rest_id, Feedback.created_at >= since)
        .options(selectinload(Feedback.scoring), selectinload(Feedback.aspects), selectinload(Feedback.sentiment_result))
    )
    if outlet_id:
        fb_q = fb_q.where(Feedback.outlet_id == outlet_id)
    fbs = list((await db.execute(fb_q)).scalars().all())
    sentiment_counts = Counter()
    lang_counts = Counter()
    aspect_negatives = Counter()
    aspect_breakdown: dict[str, Counter] = defaultdict(Counter)
    customer_ratings: list[int] = []
    estimated_ratings: list[int] = []
    pending_review_count = 0

    for f in fbs:
        lang_counts[f.language] += 1
        scoring_data = f.scoring.data if f.scoring else None
        if f.rating is not None:
            customer_ratings.append(f.rating)
        elif scoring_data and scoring_data.get("source") == "estimated" and scoring_data.get("score") is not None:
            estimated_ratings.append(int(scoring_data["score"]))

        if not f.skipped and f.sentiment_result:
            eff = f.sentiment_result.manager_override_sentiment or f.sentiment_result.overall_sentiment
            sentiment_counts[eff] += 1
            if f.sentiment_result.requires_manager_review and not f.sentiment_result.manager_reviewed:
                pending_review_count += 1
        for a in f.aspects:
            aspect_breakdown[a.category][a.sentiment] += 1
            if a.sentiment in ("negative", "needs_improvement"):
                aspect_negatives[a.category] += 1

    return {
        "total_feedback": len(fbs),
        "analyzed_feedback": sum(1 for f in fbs if not f.skipped),
        "pending_review_count": pending_review_count,
        "sentiment_distribution": dict(sentiment_counts),
        "language_distribution": dict(lang_counts),
        "aspect_breakdown": {cat: dict(cnt) for cat, cnt in aspect_breakdown.items()},
        "frequent_complaints": [{"category": k, "count": v} for k, v in aspect_negatives.most_common()],
        "average_rating": round(sum(customer_ratings) / len(customer_ratings), 2) if customer_ratings else None,
        "customer_average_rating": round(sum(customer_ratings) / len(customer_ratings), 2) if customer_ratings else None,
        "customer_rating_count": len(customer_ratings),
        "estimated_average_rating": round(sum(estimated_ratings) / len(estimated_ratings), 2) if estimated_ratings else None,
        "estimated_rating_count": len(estimated_ratings),
    }


@router.get("/analytics/employees")
async def analytics_employees(
    outlet_id: Optional[str] = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    rest_id = enforce_restaurant_scope(current_user, None)
    w_q = select(User).where(User.restaurant_id == rest_id, User.role == "waiter")
    o_q = select(Order).where(Order.restaurant_id == rest_id)
    s_q = select(ServiceSession).where(ServiceSession.restaurant_id == rest_id)
    r_q = select(ServiceRequest).where(ServiceRequest.restaurant_id == rest_id)
    if outlet_id:
        w_q = w_q.where(User.outlet_id == outlet_id)
        o_q = o_q.where(Order.outlet_id == outlet_id)
        s_q = s_q.where(ServiceSession.outlet_id == outlet_id)
        r_q = r_q.where(ServiceRequest.outlet_id == outlet_id)
    waiters = list((await db.execute(w_q)).scalars().all())
    orders = list((await db.execute(o_q)).scalars().all())
    sessions = list((await db.execute(s_q)).scalars().all())
    reqs = list((await db.execute(r_q)).scalars().all())

    rows = []
    for w in waiters:
        w_orders = [o for o in orders if o.waiter_id == w.id]
        w_sess = [s for s in sessions if s.waiter_id == w.id]
        w_reqs = [r for r in reqs if r.assigned_employee_id == w.id and r.status == "COMPLETED"]
        rows.append(
            {
                "waiter_id": w.id,
                "waiter_name": w.full_name,
                "orders_handled": len(w_orders),
                "tables_served": len(w_sess),
                "corrections": sum(1 for o in w_orders if o.was_corrected),
                "service_requests_completed": len(w_reqs),
            }
        )
    return rows


@router.get("/analytics/devices")
async def analytics_devices(
    outlet_id: Optional[str] = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    rest_id = enforce_restaurant_scope(current_user, None)
    d_q = select(Device).where(Device.restaurant_id == rest_id)
    if outlet_id:
        d_q = d_q.where(Device.outlet_id == outlet_id)
    devices = list((await db.execute(d_q)).scalars().all())
    dev_ids = {d.id for d in devices}
    events = list((await db.execute(select(DeviceEvent).where(DeviceEvent.restaurant_id == rest_id))).scalars().all())
    if outlet_id:
        events = [e for e in events if e.device_id in dev_ids]
    audio_events = list((await db.execute(select(AudioProcessingEvent).where(AudioProcessingEvent.restaurant_id == rest_id))).scalars().all())

    latencies = [a.processing_latency_ms for a in audio_events if a.processing_latency_ms > 0]
    return {
        "total_devices": len(devices),
        "connected_devices": sum(1 for d in devices if d.connection_status == "CONNECTED"),
        "avg_audio_latency_ms": round(sum(latencies) / len(latencies), 1) if latencies else 0.0,
        "recording_count": sum(1 for e in events if e.event_type in ("RECORDING_STARTED", "AUDIO_STREAM")),
        "connection_failures": sum(1 for e in events if e.event_type in ("WIFI_DISCONNECTED", "CONNECTION_ERROR")),
        "devices": [
            {
                "device_code": d.device_code,
                "status": d.connection_status,
                "battery_percent": d.battery_percent,
                "firmware_version": d.firmware_version,
            }
            for d in devices
        ],
    }


@router.get("/analytics/insights")
async def analytics_insights(
    days: int = 30,
    outlet_id: Optional[str] = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    rest_id = enforce_restaurant_scope(current_user, None)
    return await generate_database_insights(db, restaurant_id=rest_id, outlet_id=outlet_id, days=days)


@router.get("/reports/export.csv")
async def export_sales_csv(
    outlet_id: Optional[str] = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    rest_id = enforce_restaurant_scope(current_user, None)
    order_q = select(Order).where(Order.restaurant_id == rest_id).order_by(Order.created_at.desc())
    if outlet_id:
        order_q = order_q.where(Order.outlet_id == outlet_id)
    orders = list((await db.execute(order_q)).scalars().all())
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["Order Number", "Status", "Round", "Subtotal INR", "Delayed", "Created At"])
    for o in orders:
        writer.writerow([o.order_number, o.status, o.round_number, f"{o.subtotal_paise / 100:.2f}", o.is_delayed, iso_utc(o.created_at)])
    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=neuaura_orders_report.csv"},
    )


@router.get("/reports/daily.pdf")
async def export_daily_pdf(
    outlet_id: Optional[str] = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    rest_id = enforce_restaurant_scope(current_user, None)
    overview = await analytics_overview(days=1, outlet_id=outlet_id, current_user=current_user, db=db)
    rest = (await db.execute(select(Restaurant).where(Restaurant.id == rest_id))).scalar_one()

    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    y = 800
    c.setFont("Helvetica-Bold", 16)
    c.drawString(50, y, f"NEUAURA Daily Performance Summary - {rest.name}")
    y -= 28
    c.setFont("Helvetica", 11)
    lines = [
        f"Settled Sales: INR {overview['settled_sales_paise'] / 100:.2f}",
        f"Closed Visits: {overview['closed_visits']} (Active: {overview['active_visits']})",
        f"Total Confirmed Orders: {overview['total_orders']} (Kitchen Tickets: {overview['kitchen_tickets_count']})",
        f"Average Order Value: INR {overview['average_order_value_paise'] / 100:.2f}",
        f"Pending Balance: INR {overview['pending_balance_paise'] / 100:.2f}",
        f"Unique Settled Payments: {overview['unique_payment_records']}",
        f"Feedback Distribution: {overview['feedback_distribution']}",
    ]
    for line in lines:
        c.drawString(50, y, line)
        y -= 20
    c.showPage()
    c.save()
    buf.seek(0)
    return StreamingResponse(
        buf,
        media_type="application/pdf",
        headers={"Content-Disposition": "attachment; filename=neuaura_daily_report.pdf"},
    )
