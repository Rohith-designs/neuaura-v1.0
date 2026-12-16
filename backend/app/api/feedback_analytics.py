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
from app.database.session import get_db, utcnow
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
        prior = {a["category"]:a for a in analysis["aspects"]}
        aspects = []
        for row in scoring["ratings"]:
            cat, score = row["category"], row["score"]
            aspects.append(dict(category=cat, supporting_text=row["evidence"],
                related_item=prior.get(cat,{}).get("related_item"),
                sentiment="positive" if score>=4 else "negative" if score<=2 else "neutral"))
        aspects.extend(a for cat,a in prior.items() if cat != "overall_experience"
                       and not any(v['category']==cat for v in aspects))
        analysis["aspects"]=aspects
        labels={a["sentiment"] for a in aspects}
        mixed="mixed" in labels or {"negative","positive"}.issubset(labels)
        analysis["overall_sentiment"]="mixed" if mixed else "negative" if "negative" in labels else "positive" if "positive" in labels else "neutral"
        analysis["requires_manager_review"]=mixed or "negative" in labels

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

    payload = {
        "id": fb.id,
        "session_id": fb.session_id,
        "capture_method": fb.capture_method,
        "language": fb.language,
        "original_text": fb.original_text,
        "translated_text": fb.translated_text,
        "translation_error": analysis.get("translation_error"),
        "rating": fb.rating,
        "scoring": scoring,
        "skipped": fb.skipped,
        "overall_sentiment": sent_res.overall_sentiment,
        "requires_manager_review": sent_res.requires_manager_review,
        "measured_kitchen_delay_detected": sent_res.measured_kitchen_delay_detected,
        "aspects": analysis["aspects"],
        "created_at": fb.created_at.isoformat(),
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
async def list_feedback(current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    rest_id = enforce_restaurant_scope(current_user, None)
    fbs = list(
        (
            await db.execute(
                select(Feedback)
                .where(Feedback.restaurant_id == rest_id)
                .options(selectinload(Feedback.scoring), selectinload(Feedback.aspects), selectinload(Feedback.sentiment_result))
                .order_by(Feedback.created_at.desc())
            )
        )
        .scalars()
        .all()
    )
    return [
        {
            "id": f.id,
            "session_id": f.session_id,
            "capture_method": f.capture_method,
            "language": f.language,
            "original_text": f.original_text,
            "translated_text": f.translated_text,
            "rating": f.rating,
            "scoring": f.scoring.data if f.scoring else None,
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
            "created_at": f.created_at.isoformat(),
        }
        for f in fbs
    ]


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

    if outlet_id:
        sess_q = sess_q.where(ServiceSession.outlet_id == outlet_id)
        order_q = order_q.where(Order.outlet_id == outlet_id)
        ticket_q = ticket_q.where(KitchenTicket.outlet_id == outlet_id)
        bill_q = bill_q.where(Bill.outlet_id == outlet_id)
        pay_q = pay_q.where(Payment.outlet_id == outlet_id)
        fb_q = fb_q.where(Feedback.outlet_id == outlet_id)

    sessions = list((await db.execute(sess_q)).scalars().all())
    orders = list((await db.execute(order_q)).scalars().all())
    tickets = list((await db.execute(ticket_q)).scalars().all())
    bills = list((await db.execute(bill_q)).scalars().all())
    payments = list((await db.execute(pay_q)).scalars().all())
    feedbacks = list((await db.execute(fb_q)).scalars().all())
    tables = list((await db.execute(select(RestaurantTable).where(RestaurantTable.restaurant_id == rest_id))).scalars().all())
    devices = list((await db.execute(select(Device).where(Device.restaurant_id == rest_id))).scalars().all())
    users = list((await db.execute(select(User).where(User.restaurant_id == rest_id, User.role == "waiter", User.is_active == True))).scalars().all())  # noqa: E712

    settled_payments = [p for p in payments if p.status == "SUCCEEDED"]
    settled_sales_paise = sum(p.amount_paise for p in settled_payments)
    pending_balance_paise = sum(b.remaining_paise for b in bills)

    closed_sessions = [s for s in sessions if s.status == "CLOSED" and _as_utc(s.created_at) >= since]
    active_sessions = [s for s in sessions if s.status == "ACTIVE"]
    customers_served = sum(s.customer_count for s in closed_sessions) or sum(s.customer_count for s in active_sessions)

    valid_orders = [o for o in orders if o.status not in ("CANCELLED", "REJECTED")]
    avg_order_value_paise = (sum(o.subtotal_paise for o in valid_orders) // len(valid_orders)) if valid_orders else 0

    prep_durations = [
        (o.ready_at - o.created_at).total_seconds() / 60.0
        for o in valid_orders
        if o.ready_at and o.created_at
    ]
    avg_prep_minutes = round(sum(prep_durations) / len(prep_durations), 1) if prep_durations else 0.0

    service_durations = [
        (s.ended_at - s.started_at).total_seconds() / 60.0
        for s in closed_sessions
        if s.ended_at and s.started_at
    ]
    avg_service_minutes = round(sum(service_durations) / len(service_durations), 1) if service_durations else 0.0

    dish_counts = Counter()
    for o in valid_orders:
        for it in o.items:
            if it.prep_status not in ("CANCELLED", "UNAVAILABLE"):
                dish_counts[it.item_name] += it.quantity

    sentiment_dist = Counter()
    for f in feedbacks:
        if not f.skipped and f.sentiment_result:
            eff = f.sentiment_result.manager_override_sentiment or f.sentiment_result.overall_sentiment
            sentiment_dist[eff] += 1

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
        "avg_service_duration_minutes": avg_service_minutes,
        "pending_balance_paise": pending_balance_paise,
        "unique_payment_records": len(settled_payments),
        "delayed_orders_count": sum(1 for o in valid_orders if o.is_delayed),
        "feedback_distribution": dict(sentiment_dist),
        "mixed_feedback_count": sentiment_dist.get("mixed", 0),
        "popular_dishes": [{"item_name": name, "quantity": qty} for name, qty in dish_counts.most_common(10)],
    }


@router.get("/analytics/sales")
async def analytics_sales(days: int = 30, current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    rest_id = enforce_restaurant_scope(current_user, None)
    since = _window_start(days)
    payments = list(
        (await db.execute(select(Payment).where(Payment.restaurant_id == rest_id, Payment.created_at >= since, Payment.status == "SUCCEEDED")))
        .scalars()
        .all()
    )
    bills = list((await db.execute(select(Bill).where(Bill.restaurant_id == rest_id, Bill.created_at >= since))).scalars().all())
    orders = list(
        (await db.execute(select(Order).where(Order.restaurant_id == rest_id, Order.created_at >= since).options(selectinload(Order.items))))
        .scalars()
        .all()
    )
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
        if o.status in ("CANCELLED", "REJECTED"):
            continue
        peak_hours[o.created_at.strftime("%H:00")] += 1
        for it in o.items:
            if it.prep_status not in ("CANCELLED", "UNAVAILABLE"):
                rev_by_cat[item_cat.get(it.menu_item_id, "Other")] += it.line_total_paise
                rev_by_dish[it.item_name] += it.line_total_paise

    return {
        "total_settled_paise": sum(p.amount_paise for p in payments),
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
async def analytics_menu(days: int = 30, current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    rest_id = enforce_restaurant_scope(current_user, None)
    since = _window_start(days)
    orders = list(
        (await db.execute(select(Order).where(Order.restaurant_id == rest_id, Order.created_at >= since).options(selectinload(Order.items))))
        .scalars()
        .all()
    )
    menu_items = list((await db.execute(select(MenuItem).where(MenuItem.restaurant_id == rest_id))).scalars().all())
    qty_by_item = Counter()
    cust_counts = Counter()
    for o in orders:
        if o.status in ("CANCELLED", "REJECTED"):
            continue
        for it in o.items:
            if it.prep_status not in ("CANCELLED", "UNAVAILABLE"):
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
async def analytics_service(days: int = 30, current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    rest_id = enforce_restaurant_scope(current_user, None)
    since = _window_start(days)
    orders = list((await db.execute(select(Order).where(Order.restaurant_id == rest_id, Order.created_at >= since))).scalars().all())
    reqs = list((await db.execute(select(ServiceRequest).where(ServiceRequest.restaurant_id == rest_id, ServiceRequest.created_at >= since))).scalars().all())

    accept_mins = [(o.accepted_at - o.created_at).total_seconds() / 60 for o in orders if o.accepted_at]
    prep_mins = [(o.ready_at - o.accepted_at).total_seconds() / 60 for o in orders if o.ready_at and o.accepted_at]
    serve_mins = [(o.served_at - o.ready_at).total_seconds() / 60 for o in orders if o.served_at and o.ready_at]
    req_mins = [(r.completed_at - r.created_at).total_seconds() / 60 for r in reqs if r.completed_at]

    return {
        "avg_accept_minutes": round(sum(accept_mins) / len(accept_mins), 2) if accept_mins else 0.0,
        "avg_prep_minutes": round(sum(prep_mins) / len(prep_mins), 2) if prep_mins else 0.0,
        "avg_ready_to_served_minutes": round(sum(serve_mins) / len(serve_mins), 2) if serve_mins else 0.0,
        "delayed_orders": sum(1 for o in orders if o.is_delayed),
        "rejected_orders": sum(1 for o in orders if o.status == "REJECTED"),
        "cancelled_orders": sum(1 for o in orders if o.status == "CANCELLED"),
        "corrected_orders": sum(1 for o in orders if o.was_corrected),
        "avg_service_request_minutes": round(sum(req_mins) / len(req_mins), 2) if req_mins else 0.0,
    }


@router.get("/analytics/feedback")
async def analytics_feedback(days: int = 30, current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    rest_id = enforce_restaurant_scope(current_user, None)
    since = _window_start(days)
    fbs = list(
        (
            await db.execute(
                select(Feedback)
                .where(Feedback.restaurant_id == rest_id, Feedback.created_at >= since)
                .options(selectinload(Feedback.scoring), selectinload(Feedback.aspects), selectinload(Feedback.sentiment_result))
            )
        )
        .scalars()
        .all()
    )
    sentiment_counts = Counter()
    lang_counts = Counter()
    aspect_negatives = Counter()
    ratings = [f.rating for f in fbs if f.rating is not None]
    for f in fbs:
        lang_counts[f.language] += 1
        if f.sentiment_result:
            eff = f.sentiment_result.manager_override_sentiment or f.sentiment_result.overall_sentiment
            sentiment_counts[eff] += 1
        for a in f.aspects:
            if a.sentiment == "negative":
                aspect_negatives[a.category] += 1

    return {
        "total_feedback": len(fbs),
        "sentiment_distribution": dict(sentiment_counts),
        "language_distribution": dict(lang_counts),
        "frequent_complaints": [{"category": k, "count": v} for k, v in aspect_negatives.most_common()],
        "average_rating": round(sum(ratings) / len(ratings), 2) if ratings else None,
    }


@router.get("/analytics/employees")
async def analytics_employees(current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    rest_id = enforce_restaurant_scope(current_user, None)
    waiters = list((await db.execute(select(User).where(User.restaurant_id == rest_id, User.role == "waiter"))).scalars().all())
    orders = list((await db.execute(select(Order).where(Order.restaurant_id == rest_id))).scalars().all())
    sessions = list((await db.execute(select(ServiceSession).where(ServiceSession.restaurant_id == rest_id))).scalars().all())
    reqs = list((await db.execute(select(ServiceRequest).where(ServiceRequest.restaurant_id == rest_id))).scalars().all())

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
async def analytics_devices(current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    rest_id = enforce_restaurant_scope(current_user, None)
    devices = list((await db.execute(select(Device).where(Device.restaurant_id == rest_id))).scalars().all())
    events = list((await db.execute(select(DeviceEvent).where(DeviceEvent.restaurant_id == rest_id))).scalars().all())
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
async def export_sales_csv(current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    rest_id = enforce_restaurant_scope(current_user, None)
    orders = list(
        (await db.execute(select(Order).where(Order.restaurant_id == rest_id).order_by(Order.created_at.desc())))
        .scalars()
        .all()
    )
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["Order Number", "Status", "Round", "Subtotal INR", "Delayed", "Created At"])
    for o in orders:
        writer.writerow([o.order_number, o.status, o.round_number, f"{o.subtotal_paise / 100:.2f}", o.is_delayed, o.created_at.isoformat()])
    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=neuaura_orders_report.csv"},
    )


@router.get("/reports/daily.pdf")
async def export_daily_pdf(current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    rest_id = enforce_restaurant_scope(current_user, None)
    overview = await analytics_overview(days=1, current_user=current_user, db=db)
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
