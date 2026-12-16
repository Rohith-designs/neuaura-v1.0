"""Replay Telugu restaurant speech using the repository menu. No live API needed."""
import json
import asyncio
from pathlib import Path
from types import SimpleNamespace as Row

import pytest

from app.ai.extraction.engine import deterministic_extract_order as extract
from app.ai.translation.provider import translate_text
from app.ai.sentiment.voice_review import review


SPOKEN = """చెప్పండి సార్ మీకు ఏం కావాలి? మాకు ఒక ప్లేట్ ఇడ్లీ తీసుకోండి మరియు ఒక మసాలా దోస. ఆ మసాలా దోసలో ఆనియన్స్ కొంచెం తక్కువ వేయండి అండ్ ఒక లస్సీ. ఓకే సార్ ఫైనల్గా ఒక మసాలా దోస, ఒక ప్లేట్ ఇడ్లీ, ఒక లస్సీ. మసాలా దోసలో కొంచెం ఆనియన్స్ తక్కువ. ఓకే అంతే కదా సార్? యా అంతే థ్యాంక్ యూ సార్."""


@pytest.mark.parametrize(
    ("text", "source", "target", "expected"),
    [
        ("మీ ఆర్డర్ 10 నిమిషాల్లో సిద్ధంగా ఉంటుంది", "te", "en", "Your order will be ready in 10 minutes."),
        ("నమస్కారం", "te", "en", "Hello."),
        ("Your order will be ready in 10 minutes", "en", "te", "మీ ఆర్డర్ 10 నిమిషాల్లో సిద్ధంగా ఉంటుంది."),
    ],
)
def test_waiter_translation(text, source, target, expected):
    result = asyncio.run(translate_text(text, source_language=source, target_language=target))
    assert result["translated_text"] == expected


def test_telugu_order_customization_is_translated_before_extraction(menu):
    telugu = "ఒక మసాలా దోస, మసాలా దోసలో ఆనియన్స్ కొంచెం తక్కువ అండ్ ఎక్స్ట్రా లెమన్"
    english = asyncio.run(
        translate_text(telugu, source_language="te", target_language="en")
    )["translated_text"]
    draft = extract(english, menu)
    assert len(draft["items"]) == 1
    assert draft["items"][0]["item_name"] == "Masala Dosa"
    assert draft["items"][0]["quantity"] == 1
    assert draft["items"][0]["notes"] == "Less onions; Extra lemon"


@pytest.mark.parametrize(
    ("text", "source"),
    [
        ("భోజనం చాలా బాగుంది కానీ సర్వీస్ ఆలస్యమైంది", "te"),
        ("खाना बहुत अच्छा था लेकिन सेवा देर से मिली", "hi"),
    ],
)
def test_feedback_normalizes_to_english_for_scoring(text, source):
    translated = asyncio.run(
        translate_text(text, source_language=source, target_language="en")
    )["translated_text"]
    scoring = review(translated)
    assert scoring["ratings"]
    assert translated == "The food was excellent but the service was slow."


@pytest.fixture(scope="module")
def menu():
    fixture = Path(__file__).resolve().parents[2] / "fixtures" / "seed_menu_items.json"
    rows = json.loads(fixture.read_text(encoding="utf-8"))
    return [
        Row(
            id=m["item_id"], item_code=m["item_id"], name=m["name"],
            price_paise=m["price_paise"], is_active=True, available=m["available"],
            multilingual_names=m["multilingual_names"],
            aliases=[Row(alias=a) for a in m["aliases"]],
            modifiers=[Row(name=a) for a in m["allowed_customizations"]],
        ) for m in rows
    ]


def assert_correct_draft(draft):
    assert draft["estimated_total_paise"] == 26000
    assert len(draft["items"]) == 3
    assert {row["item_name"]: (row["quantity"], row["notes"]) for row in draft["items"]} == {
        "Idli (2 pcs)": (1, ""),
        "Masala Dosa": (1, "Less onions"),
        "Sweet Lassi": (1, ""),
    }
    assert not any(row["customizations"] for row in draft["items"])


@pytest.mark.parametrize("cue", [
    "ఫైనల్గా", "ఫైనల్‌గా", "ఫైనల్ గా", "ఫైనలగా", "ఫైనల్ ఆర్డర్", "మొత్తంగా", "final ga",
])
def test_readback_cues(menu, cue):
    draft = extract(SPOKEN.replace("ఫైనల్గా", cue), menu)
    assert_correct_draft(draft)
    assert draft["requires_clarification"]  # keep human review before kitchen submission


def test_readback_without_punctuation(menu):
    assert_correct_draft(extract(SPOKEN.translate(str.maketrans("", "", ".,?")), menu))


def test_modifier_before_summary_only(menu):
    text = SPOKEN.replace("మసాలా దోసలో కొంచెం ఆనియన్స్ తక్కువ.", "")
    assert_correct_draft(extract(text, menu))


def test_modifier_after_summary_only(menu):
    text = SPOKEN.replace("ఆ మసాలా దోసలో ఆనియన్స్ కొంచెం తక్కువ వేయండి అండ్ ", "")
    assert_correct_draft(extract(text, menu))


def test_readback_in_second_capture(menu):
    first, last = SPOKEN.split("ఓకే సార్ ఫైనల్గా")
    previous = extract(first, menu)["items"]
    assert_correct_draft(extract("ఫైనల్గా " + last, menu, previous))


@pytest.mark.parametrize("modifier", [
    "ఆ మసాలా దోసలో ఆనియన్స్ కొంచెం తక్కువ వేయండి",
    "మసాలా దోసాలో కొంచెం ఆనియన్స్ తక్కువ",
    "మసాలా దోశలో ఉల్లిపాయలు కాస్త తక్కువ",
    "మసాలా దోసలో తక్కువ ఉల్లిపాయలు",
    "masala dosa lo onions konchem takkuva",
])
def test_references_across_dishes_and_captures(menu, modifier):
    first = extract("ఒక మసాలా దోస, ఒక ప్లేట్ ఇడ్లీ, ఒక లస్సీ", menu)
    updated = extract(modifier, menu, first["items"])
    assert_correct_draft(updated)
    assert_correct_draft(extract(modifier, menu, updated["items"]))


@pytest.mark.parametrize("additional", ["ఇంకో ఇడ్లీ", "ఇంకా ఒక ఇడ్లీ", "మరో ఇడ్లీ", "ఫైనల్గా ఇంకో ఇడ్లీ"])
def test_genuine_second_plate(menu, additional):
    draft = extract("ఒక ఇడ్లీ " + additional, menu)
    assert draft["estimated_total_paise"] == 12000
    assert draft["items"][0]["quantity"] == 2


def test_final_new_drink_does_not_replace_order(menu):
    result = extract("ఒక మసాలా దోస. ఫైనల్గా ఒక లస్సీ", menu)
    assert result["estimated_total_paise"] == 20000


def test_two_repeated_is_two(menu):
    result = extract("రెండు ఇడ్లీ. ఫైనల్గా రెండు ఇడ్లీ", menu)
    assert result["estimated_total_paise"] == 12000


def test_no_onion_is_distinct(menu):
    draft = extract("ఒక మసాలా దోస. ఆ మసాలా దోసలో ఆనియన్స్ వద్దు.", menu)
    assert draft["items"][0]["customizations"] == ["No onions"]
    assert draft["items"][0]["notes"] == ""


def test_reference_without_dish_is_not_a_sale(menu):
    draft = extract("ఒక లస్సీ. మసాలా దోసలో ఆనియన్స్ తక్కువ.", menu)
    assert draft["requires_clarification"]
    assert draft["estimated_total_paise"] == 9000
    assert draft["items"][0]["notes"] == ""


def test_mixed_lemon_note(menu):
    draft = extract("ఒక మసాలా దోస. మసాలా దోసలో ఆనియన్స్ తక్కువ అండ్ ఎక్స్ట్రా లెమన్.", menu)
    assert draft["items"][0]["notes"] == "Less onions; Extra lemon"


def test_final_new_drink_in_separate_capture(menu):
    first = extract("ఒక మసాలా దోస", menu)
    result = extract("ఫైనల్గా ఒక లస్సీ", menu, first["items"])
    assert result["estimated_total_paise"] == 20000


def test_generic_dosa_reference_is_unambiguous(menu):
    result = extract("ఒక మసాలా దోస, ఒక ఇడ్లీ, ఒక లస్సీ. ఆ దోసలో ఆనియన్స్ తక్కువ.", menu)
    assert_correct_draft(result)


def test_two_different_dosas_require_clarification(menu):
    result = extract("ఒక మసాలా దోస, ఒక ప్లేన్ దోస. ఆ దోసలో ఆనియన్స్ తక్కువ.", menu)
    assert len(result["items"]) == 2
    assert result["requires_clarification"]
    assert any("Which dosa" in q for q in result["clarification_questions"])
    assert not any(row["notes"] for row in result["items"])


def test_quantity_split_preserves_number_in_menu_name(menu):
    draft = extract("ఒక చికెన్ 65 ఒక ఇడ్లీ", menu)
    assert {x["item_name"]: x["quantity"] for x in draft["items"]} == {"Chicken 65": 1, "Idli (2 pcs)": 1}
