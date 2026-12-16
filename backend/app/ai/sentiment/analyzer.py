import re
from typing import Optional

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.translation.provider import detect_language, translate_text
from app.models import Order, OrderItem

POSITIVE_WORDS = {
    "good", "great", "amazing", "awesome", "excellent", "tasty", "delicious", "loved",
    "fresh", "fast", "quick", "friendly", "polite", "clean", "nice", "perfect", "warm",
    "generous", "reasonable", "worth", "attentive", "hot", "flavorful", "flavourful",
    "bagundi", "baagundi", "super", "superb", "manchiga", "chala bagundi",
    "achha", "accha", "badhiya", "badiya", "mast", "swadisht", "laajawab",
    "బాగుంది", "చాలా బాగుంది", "अच्छा", "बढ़िया", "स्वादिष्ट",
}

NEGATIVE_WORDS = {
    "bad", "worst", "terrible", "awful", "late", "slow", "delay", "delayed",
    "cold", "lukewarm", "salty", "bland", "stale", "rude", "dirty", "expensive", "overpriced",
    "small", "tiny", "missing", "wrong", "problem", "issue", "poor", "noisy", "loud",
    "unhygienic", "oily", "greasy", "burnt", "undercooked", "overcooked",
    "baagoledu", "bagoledu", "baledu", "alasyam", "konchem late",
    "kharab", "bekar", "thanda", "der", "mehenga",
    "బాగోలేదు", "ఆలస్యం", "खराब", "बेकार", "देर", "ठंडा",
}

NEGATIVE_PHRASES = re.compile(
    r"\b(?:too spicy|overly spicy|very spicy|way too spicy|too salty|too oily|too sweet|"
    r"took too long|took forever|too slow|very slow|not hot|not warm|not fresh|"
    r"not clean|not worth|not good|not great|not happy|less quantity|small portion)\b",
    re.I,
)

NEEDS_IMPROVEMENT_PHRASES = re.compile(
    r"\b(?:could be improved|can be improved|needs improvement|could be better|can be better|"
    r"room for improvement|slightly better|average)\b",
    re.I,
)

ASPECT_KEYWORDS: list[tuple[str, re.Pattern]] = [
    ("spice_preference", re.compile(r"\b(spicy|spice|chilli|chili|mirchi|karam|teekha|bland|mild)\b", re.I)),
    ("food_temperature", re.compile(r"\b(cold|lukewarm|warm|hot|steaming|temperature|thanda|chilled)\b", re.I)),
    ("taste", re.compile(r"\b(taste|tasty|flavor|flavour|flavorful|flavourful|salty|sweet|swadisht)\b", re.I)),
    ("service_speed", re.compile(r"\b(service|wait|waited|late|slow|delay|delayed|fast|quick|time|minutes|took too long|too long|alasyam|der)\b", re.I)),
    ("staff_behaviour", re.compile(r"\b(waiter|staff|server|manager|behaviour|behavior|polite|rude|friendly|attentive|helpful)\b", re.I)),
    ("portion_size", re.compile(r"\b(portion|quantity|size|filling|small|tiny|generous|enough)\b", re.I)),
    ("cleanliness", re.compile(r"\b(clean|cleanliness|hygiene|hygienic|dirty|unhygienic|table|washroom|neat)\b", re.I)),
    ("ambience", re.compile(r"\b(ambience|ambiance|music|noise|noisy|loud|seating|atmosphere|lighting)\b", re.I)),
    ("pricing", re.compile(r"\b(price|pricing|expensive|overpriced|cheap|value|worth|bill|reasonable)\b", re.I)),
    ("food_quality", re.compile(r"\b(food|biryani|dosa|idli|curry|naan|soda|coffee|lassi|quality|delicious|fresh|stale|burnt|undercooked|overcooked|meal|dish)\b", re.I)),
]

CONTRAST_SPLIT = re.compile(
    r"[,;.!?।]+|\b(?:kani|kaani|lekin|but|however|although|yet|par)\b|కానీ|लेकिन|\band\s+(?=(?:the |our )?(?:food|service|waiter|staff|taste|ambience|portion|cleanliness|pricing|price)\b)",
    re.I,
)

WAITER_QUESTION_RE = re.compile(
    r"^\s*(?:waiter|staff)\s*:|^(?:how (?:was|were|did|would)|would you|can you rate|did you|please rate|anything else)\b",
    re.I,
)


def _strip_waiter_questions(text: str) -> str:
    """Separate waiter prompts/questions from customer feedback turns when distinguishable."""
    turns = re.split(r"(?<=[?!।])|(?<!\d)\.(?=\s|$)|\n+", text)
    kept: list[str] = []
    for raw_turn in turns:
        t = raw_turn.strip()
        if not t:
            continue
        if re.match(r"^\s*(?:waiter|staff)\s*:", t, re.I):
            continue
        t = re.sub(r"^\s*(?:customer|guest)\s*:\s*", "", t, flags=re.I).strip()
        if t.endswith("?") or WAITER_QUESTION_RE.match(t):
            continue
        kept.append(t)
    return ". ".join(kept)


def _score_clause(clause: str) -> str:
    lower = clause.lower()
    if NEEDS_IMPROVEMENT_PHRASES.search(lower):
        return "needs_improvement"
    neg_phrase_hits = len(NEGATIVE_PHRASES.findall(lower))
    pos_hits = sum(1 for w in POSITIVE_WORDS if re.search(rf"(?<!\w){re.escape(w)}(?!\w)", lower))
    neg_hits = neg_phrase_hits + sum(1 for w in NEGATIVE_WORDS if re.search(rf"(?<!\w){re.escape(w)}(?!\w)", lower))
    if pos_hits > 0 and neg_hits > 0:
        return "mixed"
    if pos_hits > 0:
        return "positive"
    if neg_hits > 0:
        return "negative"
    return "neutral"


async def analyze_feedback_sentiment(
    db: AsyncSession,
    *,
    restaurant_id: str,
    session_id: Optional[str],
    original_text: str,
    language: str = "auto",
    rating: Optional[int] = None,
) -> dict:
    clean = original_text.strip()
    detected_lang = detect_language(clean) if language == "auto" else language
    translation_error = None
    try:
        translated_res = (
            await translate_text(clean, source_language=detected_lang, target_language="en")
            if clean
            else {"translated_text": ""}
        )
    except (httpx.HTTPError, RuntimeError, ValueError) as exc:
        translated_res = {"translated_text": ""}
        translation_error = str(exc)

    # Check ordered dishes in this session for precise dish-specific attribution
    session_items: list[str] = []
    measured_delay = False
    if session_id:
        orders = list(
            (await db.execute(select(Order).where(Order.session_id == session_id))).scalars().all()
        )
        for o in orders:
            if o.is_delayed:
                measured_delay = True
            elif o.ready_at and o.created_at and (o.ready_at - o.created_at).total_seconds() > 900:
                measured_delay = True
            items = list(
                (await db.execute(select(OrderItem).where(OrderItem.order_id == o.id))).scalars().all()
            )
            session_items.extend([it.item_name for it in items])

    if not clean:
        overall = "neutral"
        if rating is not None:
            overall = "positive" if rating >= 4 else ("negative" if rating <= 2 else "neutral")
        return {
            "language": detected_lang,
            "translated_text": "",
            "translation_error": translation_error,
            "overall_sentiment": overall,
            "aspects": [],
            "requires_manager_review": overall == "negative",
            "measured_kitchen_delay_detected": measured_delay,
            "provider": "deterministic_multilingual",
        }

    analysis_raw = translated_res["translated_text"].strip() if translated_res.get("translated_text") else clean
    customer_only_text = _strip_waiter_questions(analysis_raw) or analysis_raw
    clauses = [c.strip() for c in CONTRAST_SPLIT.split(customer_only_text) if c.strip()]
    aspects: list[dict] = []
    sentiments_seen: set[str] = set()
    active_topic_hint: Optional[str] = None

    for clause in clauses:
        clause_sent = _score_clause(clause)
        matched_cats: list[str] = []
        for cat, pat in ASPECT_KEYWORDS:
            if pat.search(clause):
                matched_cats.append(cat)
        if matched_cats:
            active_topic_hint = matched_cats[0]
        if clause_sent == "neutral":
            continue
        if not matched_cats:
            matched_cats = [active_topic_hint or "overall_experience"]

        # Find related item in clause
        related_item = None
        lower_clause = clause.lower()
        for item_name in session_items:
            words = [w for w in item_name.lower().split() if len(w) >= 4]
            if item_name.lower() in lower_clause or any(w in lower_clause for w in words):
                related_item = item_name
                break
        if not related_item and "biryani" in lower_clause:
            related_item = next((i for i in session_items if "biryani" in i.lower()), "Biryani")

        for cat in matched_cats[:1]:
            sentiments_seen.add(clause_sent)
            aspects.append(
                {
                    "category": cat,
                    "sentiment": clause_sent,
                    "related_item": related_item if cat in ("food_quality", "taste", "food_temperature", "spice_preference") else None,
                    "supporting_text": clause,
                }
            )

    has_pos = "positive" in sentiments_seen
    has_neg = ("negative" in sentiments_seen) or ("needs_improvement" in sentiments_seen)
    if has_pos and has_neg:
        overall = "mixed"
    elif "mixed" in sentiments_seen:
        overall = "mixed"
    elif "negative" in sentiments_seen or "needs_improvement" in sentiments_seen:
        overall = "negative"
    elif "positive" in sentiments_seen:
        overall = "positive"
    else:
        overall = "uncertain" if len(clean.split()) > 2 else "neutral"

    if rating is not None and overall in ("neutral", "uncertain"):
        if rating >= 4:
            overall = "positive"
        elif rating <= 2:
            overall = "negative"

    requires_review = overall in ("negative", "mixed") or any(
        a["sentiment"] in ("negative", "needs_improvement") for a in aspects
    )

    return {
        "language": detected_lang,
        "translated_text": translated_res["translated_text"],
        "translation_error": translation_error,
        "overall_sentiment": overall,
        "aspects": aspects,
        "requires_manager_review": requires_review,
        "measured_kitchen_delay_detected": measured_delay,
        "provider": "deterministic_multilingual",
    }
