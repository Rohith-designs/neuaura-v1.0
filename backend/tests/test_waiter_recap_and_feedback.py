"""Focused synthetic cases. No credentials, microphone or customer data needed."""

import json
from pathlib import Path
from types import SimpleNamespace as Row
import pytest
from app.ai.extraction.engine import (
    deterministic_extract_order,
    _ground_llm_output_to_db,
)
from app.ai.sentiment.voice_review import review

RECAP = """Tell me sir, do you need anything? We need one idli, okay, one more idli and masala dosa, one masala dosa, thank you. Is there anything else you need, sir? And add a lassi, preferably sweet. Okay, thank you sir. Finally, I'm telling you, one idli, one masala dosa, and one sweet lassi."""


@pytest.fixture(scope="module")
def menu():
    seed = Path(__file__).resolve().parents[2] / "fixtures" / "seed_menu_items.json"
    return [
        Row(
            id=m["item_id"],
            item_code=m["item_id"],
            name=m["name"],
            price_paise=m["price_paise"],
            is_active=True,
            available=m["available"],
            multilingual_names=m["multilingual_names"],
            aliases=[Row(alias=a) for a in m["aliases"]],
            modifiers=[Row(name=a) for a in m["allowed_customizations"]],
        )
        for m in json.loads(seed.read_text(encoding="utf-8"))
    ]


def test_recap(menu):
    d = deterministic_extract_order(RECAP, menu)
    assert [(x["item_name"], x["quantity"]) for x in d["items"]] == [
        ("Idli (2 pcs)", 1),
        ("Masala Dosa", 1),
        ("Sweet Lassi", 1),
    ]
    assert d["estimated_total_paise"] == 26000
    assert d["requires_clarification"]


def test_addition(menu):
    d = deterministic_extract_order("One idli, one more idli.", menu)
    assert len(d["items"]) == 1 and d["items"][0]["quantity"] == 2


@pytest.mark.parametrize(
    "spoken",
    [
        "less onions, extra lemon",
        "kam pyaz, extra nimbu",
        "takkuva ullipaya, extra nimmakaya",
    ],
)
def test_message(menu, spoken):
    d = deterministic_extract_order("One masala dosa, " + spoken, menu)
    assert d["items"][0]["notes"] == "Less onions; Extra lemon"
    assert d["items"][0]["customizations"] == []


def test_recap_carries_message(menu):
    d = deterministic_extract_order(
        "One masala dosa, less onions. Final order: one masala dosa.", menu
    )
    assert d["items"][0]["notes"] == "Less onions"


def test_latest_dosa_only(menu):
    prior = deterministic_extract_order("One masala dosa", menu)["items"]
    d = deterministic_extract_order(
        "One masala dosa less onions, extra lemon", menu, prior
    )
    assert [line["notes"] for line in d["items"]] == ["", "Less onions; Extra lemon"]


def test_different_customizations(menu):
    d = deterministic_extract_order(
        "Two masala dosas, one less onions, one no onions", menu
    )
    assert len(d["items"]) == 2
    assert d["items"][0]["notes"] == "Less onions"
    assert d["items"][1]["customizations"] == ["No onions"]


def test_llm_menu_filter(menu):
    dosa = next(x for x in menu if x.name == "Masala Dosa")
    d = _ground_llm_output_to_db(
        {
            "items": [
                {
                    "item_code": dosa.item_code,
                    "quantity": 1,
                    "customizations": ["Crispy", "Less onions", "Extra lemon"],
                }
            ]
        },
        menu,
    )
    assert d["items"][0]["customizations"] == ["Crispy"]
    assert d["items"][0]["notes"] == "Less onions; Extra lemon"


@pytest.mark.parametrize(
    "utterance,source,score",
    [
        ("Overall four out of five", "customer", 4),
        ("overall 4/5", "customer", 4),
        ("5 stars", "customer", 5),
        ("Excellent", "estimated", 5),
        ("The food was good but the service was slow", "estimated", 3),
        (
            "Biryani taste chala bagundi, kani service konchem late ayyindi",
            "estimated",
            4,
        ),
        ("How many stars out of five?", "unrated", None),
        ("We waited 5 minutes", "unrated", None),
        ("Table 4", "unrated", None),
        ("", "unrated", None),
        ("Could I get 4 more napkins?", "unrated", None),
        ("చాలా బాగుంది", "estimated", 5),
        ("अच्छा", "estimated", 4),
        ("Overall 8 out of 10", "customer", 4),
        ("How would you rate us out of five? Four.", "customer", 4),
    ],
)
def test_ratings(utterance, source, score):
    r = review(utterance)
    assert (r["source"], r["score"]) == (source, score)


def test_questions():
    r = review(
        "How was the food? Excellent. How was the service? Slow. Overall? Four out of five."
    )
    assert {a["category"]: a["score"] for a in r["ratings"]} == {
        "food_quality": 5,
        "service_speed": 2,
        "overall_experience": 4,
    }
    assert r["source"] == "customer" and r["score"] == 4
    assert (
        review("Excellent", "food_quality")["ratings"][0]["category"] == "food_quality"
    )


@pytest.mark.parametrize("text", ["पांच में से चार", "ఐదు లో నాలుగు", "5 mein se 4"])
def test_localized_feedback(text):
    assert review(text)["score"] == 4
    assert review(text)["source"] == "customer"


def test_no_question_marks():
    result = review("How was the food excellent, how was the service slow")
    assert [row["score"] for row in result["ratings"]] == [5, 2]
