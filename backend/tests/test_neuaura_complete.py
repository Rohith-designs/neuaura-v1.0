import io
import math
import struct
import uuid
import wave

import pytest
from fastapi.testclient import TestClient

from app.main import app


def _make_test_wav(duration_sec: float = 0.6, freq_hz: float = 440.0) -> bytes:
    sr = 16000
    n = int(sr * duration_sec)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(2)  # dual MEMS mic test
        wf.setsampwidth(2)
        wf.setframerate(sr)
        frames = bytearray()
        for i in range(n):
            # First half speech-like burst, second half restaurant ambient noise
            amp = 7000 if i < n // 2 else 1400
            val = int(amp * math.sin(2 * math.pi * freq_hz * i / sr))
            frames.extend(struct.pack("<hh", val, val))
        wf.writeframes(bytes(frames))
    return buf.getvalue()


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        # Ensure clean slate for isolated test suite
        mgr = c.post("/api/auth/demo-login", json={"role": "restaurant_manager"}).json()
        c.post(
            "/api/admin/demo/reset-transactions",
            headers={"Authorization": f"Bearer {mgr['access_token']}"},
        )
        yield c


def _auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def test_01_health_and_menu_seed(client: TestClient):
    res = client.get("/api/health")
    assert res.status_code == 200
    body = res.json()
    assert body["product"] == "NEUAURA"
    assert body["currency"] == "INR"
    assert body["timezone"] == "Asia/Kolkata"

    mgr = client.post("/api/auth/demo-login", json={"role": "restaurant_manager"}).json()
    menu_res = client.get("/api/menu", headers=_auth(mgr["access_token"]))
    assert menu_res.status_code == 200
    items = menu_res.json()["items"]
    assert len(items) >= 50
    codes = {i["item_code"]: i for i in items}
    assert codes["CB001"]["price_paise"] == 25000
    assert codes["FL001"]["price_paise"] == 8000


def test_02_complete_20_step_acceptance_workflow(client: TestClient):
    # Step 1: Waiter logs in
    waiter_login = client.post("/api/auth/demo-login", json={"username": "waiter"})
    assert waiter_login.status_code == 200
    waiter_token = waiter_login.json()["access_token"]
    waiter_h = _auth(waiter_token)

    kitchen_token = client.post("/api/auth/demo-login", json={"username": "kitchen"}).json()["access_token"]
    kitchen_h = _auth(kitchen_token)

    cashier_token = client.post("/api/auth/demo-login", json={"username": "cashier"}).json()["access_token"]
    cashier_h = _auth(cashier_token)

    mgr_token = client.post("/api/auth/demo-login", json={"username": "manager"}).json()["access_token"]
    mgr_h = _auth(mgr_token)

    # Step 2: Waiter pairs with simulated wearable NEU-001
    pair_res = client.post(
        "/api/devices/pair",
        json={"device_code": "NEU-001", "pairing_code": "1001"},
        headers=waiter_h,
    )
    assert pair_res.status_code == 200
    device = pair_res.json()["device"]
    assert device["connection_status"] == "CONNECTED"
    assert device["led_state"] == "GREEN"

    # Step 3: Select Table 05 and start service session
    tables = client.get("/api/tables", headers=waiter_h).json()
    table_05 = next(t for t in tables if t["table_number"] == "05")
    sess_res = client.post(
        "/api/sessions",
        json={"table_id": table_05["id"], "customer_count": 3, "device_id": device["id"]},
        headers=waiter_h,
    )
    assert sess_res.status_code == 200
    session_id = sess_res.json()["id"]
    feedback_token = sess_res.json()["feedback_token"]

    # Step 4: Customer agrees to voice capture
    consent_res = client.post(
        f"/api/sessions/{session_id}/consent",
        json={"granted": True, "method": "wearable_prompt"},
        headers=waiter_h,
    )
    assert consent_res.status_code == 200
    assert consent_res.json()["consent_status"] == "GRANTED"

    # Step 5-7: Recording & structured extraction
    transcript_r1 = "Do chicken biryani, ek less spicy, ek bina onion ke, aur do fresh lime soda."
    extract_r1 = client.post(
        "/api/orders/extract",
        json={"session_id": session_id, "transcript": transcript_r1, "language": "hi-en"},
        headers=waiter_h,
    )
    assert extract_r1.status_code == 200
    draft_r1 = extract_r1.json()
    assert draft_r1["intent"] == "PLACE_ORDER"
    assert draft_r1["requires_clarification"] is False
    assert draft_r1["estimated_total_paise"] == 66000  # ₹660
    assert len(draft_r1["items"]) == 3
    assert draft_r1["items"][0]["item_code"] == "CB001"
    assert draft_r1["items"][0]["quantity"] == 1
    assert "Less spicy" in draft_r1["items"][0]["customizations"]
    assert draft_r1["items"][1]["item_code"] == "CB001"
    assert draft_r1["items"][1]["quantity"] == 1
    assert "No onions" in draft_r1["items"][1]["customizations"]
    assert draft_r1["items"][2]["item_code"] == "FL001"
    assert draft_r1["items"][2]["quantity"] == 2

    # Step 8-9: Waiter confirms (plus duplicate double-click idempotency check!)
    idem_r1 = f"confirm-r1-{uuid.uuid4()}"
    confirm_payload = {
        "session_id": session_id,
        "draft_id": draft_r1["draft_id"],
        "idempotency_key": idem_r1,
        "items": [
            {
                "menu_item_id": it["menu_item_id"],
                "quantity": it["quantity"],
                "customizations": it["customizations"],
            }
            for it in draft_r1["items"]
        ],
        "original_transcript": transcript_r1,
    }
    conf1 = client.post("/api/orders/confirm", json=confirm_payload, headers=waiter_h)
    assert conf1.status_code == 200
    assert conf1.json()["duplicate_prevented"] is False
    order1 = conf1.json()["order"]
    assert order1["subtotal_paise"] == 66000

    # Double click test
    conf1_dup = client.post("/api/orders/confirm", json=confirm_payload, headers=waiter_h)
    assert conf1_dup.status_code == 200
    assert conf1_dup.json()["duplicate_prevented"] is True

    # Kitchen receives exactly 1 ticket for Round 1
    k_orders = client.get("/api/kitchen/orders", headers=kitchen_h).json()
    assert len(k_orders) == 1
    assert k_orders[0]["status"] == "NEW"

    # Step 10: Kitchen moves order NEW -> ACCEPTED -> PREPARING -> READY
    for next_status in ("ACCEPTED", "PREPARING", "READY"):
        st_res = client.patch(
            f"/api/orders/{order1['id']}/status",
            json={"status": next_status},
            headers=kitchen_h,
        )
        assert st_res.status_code == 200
        assert st_res.json()["status"] == next_status

    # Step 11: Waiter receives notification & wearable TWO_SHORT vibration
    notifs = client.get("/api/notifications", headers=waiter_h).json()
    assert any(n["related_entity_id"] == order1["id"] and n["category"] == "KITCHEN_READY" for n in notifs)
    devs = client.get("/api/devices", headers=waiter_h).json()
    neu001 = next(d for d in devs if d["device_code"] == "NEU-001")
    assert neu001["last_vibration"] == "TWO_SHORT"
    assert neu001["led_state"] == "PURPLE"

    # Step 12: Waiter marks food SERVED
    served_res = client.patch(
        f"/api/orders/{order1['id']}/status",
        json={"status": "SERVED"},
        headers=waiter_h,
    )
    assert served_res.status_code == 200
    assert served_res.json()["status"] == "SERVED"

    # Step 13-14: Round 2 additional fresh lime soda (₹80)
    extract_r2 = client.post(
        "/api/orders/extract",
        json={"session_id": session_id, "transcript": "One more fresh lime soda please.", "language": "en"},
        headers=waiter_h,
    ).json()
    assert extract_r2["intent"] == "ADD_ITEM"
    assert extract_r2["estimated_total_paise"] == 8000

    conf2 = client.post(
        "/api/orders/confirm",
        json={
            "session_id": session_id,
            "draft_id": extract_r2["draft_id"],
            "idempotency_key": f"confirm-r2-{uuid.uuid4()}",
            "items": [
                {
                    "menu_item_id": it["menu_item_id"],
                    "quantity": it["quantity"],
                    "customizations": it["customizations"],
                }
                for it in extract_r2["items"]
            ],
        },
        headers=waiter_h,
    ).json()
    order2 = conf2["order"]
    assert order2["round_number"] == 2
    assert order2["subtotal_paise"] == 8000

    for st in ("ACCEPTED", "PREPARING", "READY"):
        client.patch(f"/api/orders/{order2['id']}/status", json={"status": st}, headers=kitchen_h)
    client.patch(f"/api/orders/{order2['id']}/status", json={"status": "SERVED"}, headers=waiter_h)

    # Step 15: Mixed Telugu-English feedback
    fb_res = client.post(
        "/api/feedback",
        json={
            "session_id": session_id,
            "capture_method": "VOICE",
            "language": "te-en",
            "original_text": "Biryani taste chala bagundi, kani service konchem late ayyindi.",
        },
        headers=waiter_h,
    )
    assert fb_res.status_code == 200
    fb_data = fb_res.json()
    assert fb_data["overall_sentiment"] == "mixed"
    aspect_map = {a["category"]: a for a in fb_data["aspects"]}
    assert aspect_map["food_quality"]["sentiment"] == "positive"
    assert aspect_map["service_speed"]["sentiment"] == "negative"

    # Step 16: Generate final bill -> ₹740 (74000 paise)
    bill_res = client.post(
        "/api/bills/generate",
        json={"session_id": session_id, "split_count": 2},
        headers=cashier_h,
    )
    assert bill_res.status_code == 200
    bill = bill_res.json()
    assert bill["total_paise"] == 74000
    assert bill["remaining_paise"] == 74000

    # Verify PDF receipt endpoint
    pdf_res = client.get(f"/api/bills/{bill['id']}/receipt.pdf", headers=cashier_h)
    assert pdf_res.status_code == 200
    assert pdf_res.content[:4] == b"%PDF"

    # Step 17: Split payment (Simulated UPI ₹500 + Cash ₹240)
    pay_upi_key = f"pay-upi-{uuid.uuid4()}"
    p1 = client.post(
        "/api/payments",
        json={"bill_id": bill["id"], "method": "UPI", "amount_paise": 50000, "idempotency_key": pay_upi_key},
        headers=cashier_h,
    ).json()
    assert p1["status"] == "SUCCEEDED"
    assert p1["bill"]["remaining_paise"] == 24000
    assert p1["bill"]["status"] == "PARTIALLY_PAID"

    # Duplicate payment callback test
    p1_dup = client.post(
        "/api/payments",
        json={"bill_id": bill["id"], "method": "UPI", "amount_paise": 50000, "idempotency_key": pay_upi_key},
        headers=cashier_h,
    ).json()
    assert p1_dup["duplicate_prevented"] is True

    p2 = client.post(
        "/api/payments",
        json={
            "bill_id": bill["id"],
            "method": "CASH",
            "amount_paise": 24000,
            "idempotency_key": f"pay-cash-{uuid.uuid4()}",
        },
        headers=cashier_h,
    ).json()
    assert p2["status"] == "SUCCEEDED"
    assert p2["bill"]["remaining_paise"] == 0
    assert p2["bill"]["status"] == "PAID"

    # Step 18: Close session
    close_res = client.post(f"/api/sessions/{session_id}/close", headers=cashier_h)
    assert close_res.status_code == 200
    assert close_res.json()["status"] == "CLOSED"

    # Step 19: Verify exact Management Dashboard analytics metrics
    ov = client.get("/api/analytics/overview?days=1", headers=mgr_h).json()
    assert ov["settled_sales_paise"] == 74000
    assert ov["closed_visits"] == 1
    assert ov["kitchen_tickets_count"] == 2
    assert ov["mixed_feedback_count"] == 1
    assert ov["unique_payment_records"] == 2
    assert ov["pending_balance_paise"] == 0

    dishes = {d["item_name"]: d["quantity"] for d in ov["popular_dishes"]}
    assert dishes["Chicken Biryani"] == 2
    assert dishes["Fresh Lime Soda"] == 3

    # Step 20: Simulate restart using a fresh TestClient against persistent SQLite DB
    with TestClient(app) as client_restarted:
        mgr2 = client_restarted.post("/api/auth/demo-login", json={"username": "manager"}).json()
        ov2 = client_restarted.get("/api/analytics/overview?days=1", headers=_auth(mgr2["access_token"])).json()
        assert ov2["settled_sales_paise"] == 74000
        assert ov2["closed_visits"] == 1
        assert ov2["kitchen_tickets_count"] == 2
        assert ov2["unique_payment_records"] == 2

    # Post-session authorized QR feedback link still works for customer!
    qr_pub = client.get(f"/api/feedback/public/{feedback_token}")
    assert qr_pub.status_code == 200
    assert qr_pub.json()["table_number"] == "05"


def test_03_nlp_edge_cases_and_rbac_and_audio_dsp(client: TestClient):
    waiter_h = _auth(client.post("/api/auth/demo-login", json={"username": "waiter"}).json()["access_token"])
    waiter2_h = _auth(client.post("/api/auth/demo-login", json={"username": "waiter2"}).json()["access_token"])

    tables = client.get("/api/tables", headers=waiter_h).json()
    table_02 = next(t for t in tables if t["table_number"] == "02")
    sess_id = client.post("/api/sessions", json={"table_id": table_02["id"], "customer_count": 2}, headers=waiter_h).json()["id"]

    # Two waiters attempting same active table -> 409 Conflict
    conflict = client.post("/api/sessions", json={"table_id": table_02["id"], "customer_count": 2}, headers=waiter2_h)
    assert conflict.status_code == 409

    # Customer refuses recording
    refuse = client.post(f"/api/sessions/{sess_id}/consent", json={"granted": False}, headers=waiter_h)
    assert refuse.status_code == 200
    assert refuse.json()["consent_status"] == "REFUSED"

    # Telugu-English mixed order
    te_en = client.post(
        "/api/orders/extract",
        json={
            "session_id": sess_id,
            "transcript": "Anna, two chicken biryanis kavali, one less spicy, one without onions and two fresh lime sodas.",
            "language": "te-en",
        },
        headers=waiter_h,
    ).json()
    assert te_en["estimated_total_paise"] == 66000

    # Quantity correction mid-utterance
    corr = client.post(
        "/api/orders/extract",
        json={
            "session_id": sess_id,
            "transcript": "Give me three chicken biryanis. Actually make it two, and one garlic naan.",
            "language": "en",
        },
        headers=waiter_h,
    ).json()
    cb_items = [i for i in corr["items"] if i["item_code"] == "CB001"]
    assert sum(i["quantity"] for i in cb_items) == 2

    # Ambiguous request -> clarification question, no guessing
    amb = client.post(
        "/api/orders/extract",
        json={"session_id": sess_id, "transcript": "One biryani please.", "language": "en"},
        headers=waiter_h,
    ).json()
    assert amb["requires_clarification"] is True
    assert len(amb["items"]) == 0
    assert len(amb["clarification_questions"]) >= 1

    # Unavailable dish (Fish Biryani FB001)
    unavail = client.post(
        "/api/orders/extract",
        json={"session_id": sess_id, "transcript": "One fish biryani and two butter naan.", "language": "en"},
        headers=waiter_h,
    ).json()
    assert any(u["item_code"] == "FB001" for u in unavail["unavailable_items"])
    assert any(i["item_code"] == "IB001" and i["quantity"] == 2 for i in unavail["items"])

    # Unauthorized role attempting restricted operation (waiter trying to generate bill/process payment or reset demo)
    unauth = client.post("/api/admin/demo/reset-transactions", headers=waiter_h)
    assert unauth.status_code == 403

    # Real audio DSP pipeline verification
    wav_bytes = _make_test_wav()
    audio_res = client.post(
        "/api/audio/process",
        files={"file": ("dual_mems.wav", wav_bytes, "audio/wav")},
        data={"noise_suppression_method": "spectral_gate_vad", "run_stt": "false"},
        headers=waiter_h,
    )
    assert audio_res.status_code == 200
    ad = audio_res.json()
    assert ad["sample_rate_hz"] == 16000
    assert ad["duration_ms"] >= 500
    assert len(ad["speech_segments"]) >= 1
    assert ad["rms_db_after"] < ad["rms_db_before"]
    assert ad["audio_deleted_after_processing"] is True

    empty_audio = client.post(
        "/api/audio/process",
        files={"file": ("empty.wav", b"", "audio/wav")},
        headers=waiter_h,
    )
    assert empty_audio.status_code == 400
    assert empty_audio.json()["detail"] == "Audio file is empty"

    same_language = client.post(
        "/api/translate-message",
        json={
            "text": "మీకు తక్కువ కారం కావాలా?",
            "source_language": "te",
            "target_language": "te",
            "session_id": sess_id,
            "speaker": "waiter",
        },
        headers=waiter_h,
    )
    assert same_language.status_code == 200
    assert same_language.json()["translated_text"] == "మీకు తక్కువ కారం కావాలా?"
    assert same_language.json()["provider"] == "identity"

    def extract(transcript: str, language: str = "auto", draft_id: str | None = None, speaker: str = "customer"):
        payload = {
            "session_id": sess_id,
            "transcript": transcript,
            "language": language,
            "speaker": speaker,
        }
        if draft_id:
            payload["existing_draft_id"] = draft_id
        response = client.post("/api/orders/extract", json=payload, headers=waiter_h)
        assert response.status_code == 200, response.text
        return response.json()

    # Multilingual menu-grounded extraction regression cases
    te_order = extract("Anna, rendu chicken biryanis, oka fresh lime soda.", "te-en")
    assert {item["item_code"]: item["quantity"] for item in te_order["items"]} == {"CB001": 2, "FL001": 1}

    split_customizations = extract("Do chicken biryani, ek less spicy aur ek without onion.", "hi-en")["items"]
    assert sorted((item["quantity"], tuple(sorted(item["customizations"]))) for item in split_customizations) == [
        (1, ("Less spicy",)),
        (1, ("No onions",)),
    ]

    english_order = extract("Three masala dosa, two coffees and one idli.", "en")["items"]
    english_by_name = {item["item_name"]: item["quantity"] for item in english_order}
    assert english_by_name["Masala Dosa"] == 3
    assert english_by_name["South Indian Filter Coffee"] == 2
    assert english_by_name["Idli (2 pcs)"] == 1

    corrected = extract("Two chicken biryanis kavali. Actually make it three.", "te-en")["items"]
    assert sum(item["quantity"] for item in corrected if item["item_code"] == "CB001") == 3

    first_round = extract("One paneer butter masala, three butter naan, and one lassi.")
    cancelled = extract("Cancel the lassi.", draft_id=first_round["draft_id"])["items"]
    assert {item["item_name"] for item in cancelled} == {"Paneer Butter Masala", "Butter Naan"}

    ambiguous = extract("One biryani.")
    assert ambiguous["requires_clarification"] is True
    assert ambiguous["items"] == []

    availability = extract("Is chicken biryani available?")
    assert availability["intent"] == "ASK_MENU"
    assert availability["items"] == []

    negative_replacement = extract("Chicken biryani vaddu, veg biryani kavali.", "te-en")["items"]
    assert any("Veg Biryani" in item["item_name"] for item in negative_replacement)
    assert not any(item["item_code"] == "CB001" for item in negative_replacement)

    customized = extract("Two chicken biryanis, both less spicy, extra raita only for one.")["items"]
    assert sorted((item["quantity"], tuple(sorted(item["customizations"]))) for item in customized) == [
        (1, ("Extra raita", "Less spicy")),
        (1, ("Less spicy",)),
    ]

    suggested = extract("One chicken biryani.")
    waiter_question = extract(
        "Do you want two chicken biryanis?",
        draft_id=suggested["draft_id"],
        speaker="waiter",
    )
    assert waiter_question["intent"] == "ASK_CONFIRMATION"
    assert sum(item["quantity"] for item in waiter_question["items"]) == 1
    confirmed = extract("Yes.", draft_id=suggested["draft_id"])["items"]
    assert sum(item["quantity"] for item in confirmed) == 1

    additional = extract("One more fresh lime soda.")
    assert additional["intent"] == "ADD_ITEM"
    assert [(item["item_code"], item["quantity"]) for item in additional["items"]] == [("FL001", 1)]

    water_and_service = extract("Water bottle and two extra spoons, please.")
    assert any(item["item_code"] == "BV007" for item in water_and_service["items"])
    assert any(request["request_type"] == "SPOONS" for request in water_and_service["service_requests"])

    feedback = extract("The biryani was good but the service was slow.")
    assert feedback["intent"] == "PROVIDE_FEEDBACK"
    assert feedback["items"] == []

    telugu_order = extract("రెండు మసాలా దోసెలు, ఒక కాఫీ ఇవ్వండి.", "te")
    telugu_by_name = {item["item_name"]: item["quantity"] for item in telugu_order["items"]}
    assert telugu_by_name["Masala Dosa"] == 2
    assert telugu_by_name["South Indian Filter Coffee"] == 1

    hindi_order = extract("एक पनीर बटर मसाला और तीन बटर नान।", "hi")["items"]
    hindi_by_name = {item["item_name"]: item["quantity"] for item in hindi_order}
    assert hindi_by_name["Paneer Butter Masala"] == 1
    assert hindi_by_name["Butter Naan"] == 3
