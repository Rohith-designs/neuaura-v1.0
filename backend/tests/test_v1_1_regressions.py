import asyncio
import io
import math
import os
import shutil
import sqlite3
import struct
import subprocess
import sys
import uuid
import wave
from datetime import datetime, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.ai.sentiment.analyzer import analyze_feedback_sentiment
from app.database import session as db_session_mod
from app.database.seed import seed_database
from app.database.session import Base, get_db
from app.main import app


BACKEND_DIR = Path(__file__).resolve().parent.parent


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _make_wav(duration_sec: float = 0.5, freq_hz: float = 440.0) -> bytes:
    sr = 16000
    n = int(sr * duration_sec)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        frames = bytearray()
        for i in range(n):
            amp = 6000 if i < n // 2 else 1200
            frames.extend(struct.pack("<h", int(amp * math.sin(2 * math.pi * freq_hz * i / sr))))
        wf.writeframes(bytes(frames))
    return buf.getvalue()


@pytest.fixture(scope="module")
def seeded_template_db(tmp_path_factory) -> Path:
    """Create and seed one template SQLite DB once per module inside tmp_path."""
    tpl_dir = tmp_path_factory.mktemp("neuaura_v1_1_tpl")
    tpl_file = tpl_dir / "template_v1_1.db"
    async_url = f"sqlite+aiosqlite:///{tpl_file.as_posix()}"

    tpl_engine = create_async_engine(
        async_url,
        echo=False,
        future=True,
        connect_args={"check_same_thread": False},
    )
    tpl_maker = async_sessionmaker(bind=tpl_engine, class_=AsyncSession, expire_on_commit=False, autoflush=False)

    async def _build():
        async with tpl_engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        async with tpl_maker() as db:
            await seed_database(db)
        await tpl_engine.dispose()

    asyncio.run(_build())
    return tpl_file


@pytest.fixture()
def isolated_client(tmp_path: Path, seeded_template_db: Path, monkeypatch):
    """Run each test against its own copied temporary SQLite database without touching neuaura.db."""
    db_file = tmp_path / "isolated_v1_1.db"
    shutil.copyfile(seeded_template_db, db_file)
    async_url = f"sqlite+aiosqlite:///{db_file.as_posix()}"

    iso_engine = create_async_engine(
        async_url,
        echo=False,
        future=True,
        connect_args={"check_same_thread": False},
    )
    iso_session_maker = async_sessionmaker(
        bind=iso_engine,
        class_=AsyncSession,
        expire_on_commit=False,
        autoflush=False,
    )

    async def _override_get_db():
        async with iso_session_maker() as db:
            yield db

    monkeypatch.setattr(db_session_mod, "async_engine", iso_engine)
    monkeypatch.setattr(db_session_mod, "AsyncSessionLocal", iso_session_maker)
    app.dependency_overrides[get_db] = _override_get_db

    try:
        with TestClient(app) as client:
            yield client, iso_session_maker
    finally:
        app.dependency_overrides.pop(get_db, None)
        asyncio.run(iso_engine.dispose())


def _login_tokens(client: TestClient) -> dict[str, str]:
    tokens = {}
    for key, body in (
        ("waiter", {"username": "waiter"}),
        ("waiter2", {"username": "waiter2"}),
        ("kitchen", {"username": "kitchen"}),
        ("cashier", {"username": "cashier"}),
        ("manager", {"username": "manager"}),
    ):
        res = client.post("/api/auth/demo-login", json=body)
        assert res.status_code == 200, res.text
        tokens[key] = res.json()["access_token"]
    return tokens


def _menu_by_code(client: TestClient, token: str) -> dict[str, dict]:
    res = client.get("/api/menu", headers=_auth(token))
    assert res.status_code == 200
    return {item["item_code"]: item for item in res.json()["items"]}


def _open_table_session(client: TestClient, token: str, table_number: str = "01", grant_consent: bool = False) -> tuple[dict, str]:
    tables = client.get("/api/tables", headers=_auth(token)).json()
    table = next(t for t in tables if t["table_number"] == table_number)
    sess = client.post(
        "/api/sessions",
        json={"table_id": table["id"], "customer_count": 2},
        headers=_auth(token),
    )
    assert sess.status_code in (200, 201), sess.text
    sess_id = sess.json()["id"]
    if grant_consent:
        c_res = client.post(
            f"/api/sessions/{sess_id}/consent",
            json={"granted": True, "method": "verbal"},
            headers=_auth(token),
        )
        assert c_res.status_code == 200
    return table, sess_id


def test_01_04_multi_round_idempotency_retry_and_concurrency(isolated_client):
    client, _ = isolated_client
    toks = _login_tokens(client)
    menu = _menu_by_code(client, toks["waiter"])
    table, sess_id = _open_table_session(client, toks["waiter"], "01")

    # Concurrent waiter attempting to open active session on same occupied table -> 409
    conc_sess = client.post(
        "/api/sessions",
        json={"table_id": table["id"], "customer_count": 3},
        headers=_auth(toks["waiter2"]),
    )
    assert conc_sess.status_code == 409

    md = menu["SB003"]  # Masala Dosa Rs 110 (11000 paise)
    cb = menu["CB001"]  # Chicken Biryani Rs 250 (25000 paise)

    key_r1 = f"r1-{uuid.uuid4()}"
    payload_r1 = {
        "session_id": sess_id,
        "idempotency_key": key_r1,
        "items": [{"menu_item_id": md["id"], "quantity": 1, "customizations": []}],
    }
    r1 = client.post("/api/orders/confirm", json=payload_r1, headers=_auth(toks["waiter"]))
    assert r1.status_code == 200, r1.text
    assert r1.json()["duplicate_prevented"] is False
    assert r1.json()["order"]["round_number"] == 1
    assert r1.json()["order"]["subtotal_paise"] == 11000

    # Network retry / double-click with SAME idempotency_key & SAME payload -> idempotent return
    r1_retry = client.post("/api/orders/confirm", json=payload_r1, headers=_auth(toks["waiter"]))
    assert r1_retry.status_code == 200
    assert r1_retry.json()["duplicate_prevented"] is True
    assert r1_retry.json()["order"]["id"] == r1.json()["order"]["id"]

    # Conflicting payload reusing SAME idempotency_key -> 409 Conflict
    payload_conflict = {
        "session_id": sess_id,
        "idempotency_key": key_r1,
        "items": [{"menu_item_id": cb["id"], "quantity": 1, "customizations": []}],
    }
    conflict_res = client.post("/api/orders/confirm", json=payload_conflict, headers=_auth(toks["waiter"]))
    assert conflict_res.status_code == 409

    # Fresh submission identifier for Round 2 -> succeeds cleanly as Round 2!
    key_r2 = f"r2-{uuid.uuid4()}"
    payload_r2 = {
        "session_id": sess_id,
        "idempotency_key": key_r2,
        "items": [{"menu_item_id": cb["id"], "quantity": 1, "customizations": []}],
    }
    r2 = client.post("/api/orders/confirm", json=payload_r2, headers=_auth(toks["waiter"]))
    assert r2.status_code == 200, r2.text
    assert r2.json()["duplicate_prevented"] is False
    assert r2.json()["order"]["round_number"] == 2
    assert r2.json()["order"]["subtotal_paise"] == 25000

    # Check total tickets and zero duplicate tickets
    orders = client.get(f"/api/orders?session_id={sess_id}", headers=_auth(toks["waiter"])).json()
    assert len(orders) == 2
    assert sum(o["subtotal_paise"] for o in orders) == 36000
    assert len({o["ticket_number"] for o in orders}) == 2


def test_05_table_transfer_and_17_waiter_notification_routing(isolated_client):
    client, _ = isolated_client
    toks = _login_tokens(client)
    menu = _menu_by_code(client, toks["waiter"])

    # Disable shared food-runner mode to verify strict waiter ownership & isolation
    upd = client.patch(
        "/api/restaurants/settings",
        json={"shared_food_runner_mode": False},
        headers=_auth(toks["manager"]),
    )
    assert upd.status_code == 200

    table, sess_id = _open_table_session(client, toks["waiter"], "03")
    r1 = client.post(
        "/api/orders/confirm",
        json={
            "session_id": sess_id,
            "idempotency_key": f"ord-{uuid.uuid4()}",
            "items": [{"menu_item_id": menu["SB003"]["id"], "quantity": 1, "customizations": []}],
        },
        headers=_auth(toks["waiter"]),
    )
    order_id = r1.json()["order"]["id"]

    # Move ticket to READY
    for st in ("ACCEPTED", "PREPARING", "READY"):
        res = client.patch(f"/api/orders/{order_id}/status", json={"status": st}, headers=_auth(toks["kitchen"]))
        assert res.status_code == 200

    # Only waiter (assigned) receives ORDER_READY notification; waiter2 does NOT
    w1_notifs = client.get("/api/notifications", headers=_auth(toks["waiter"])).json()
    w2_notifs = client.get("/api/notifications", headers=_auth(toks["waiter2"])).json()
    assert any(n["related_entity_id"] == order_id for n in w1_notifs)
    assert not any(n["related_entity_id"] == order_id for n in w2_notifs)

    # waiter2 cannot mark waiter's ready order SERVED -> 403
    unauth_serve = client.patch(f"/api/orders/{order_id}/status", json={"status": "SERVED"}, headers=_auth(toks["waiter2"]))
    assert unauth_serve.status_code == 403

    # Transfer table from waiter to waiter2
    emps = client.get("/api/employees", headers=_auth(toks["manager"])).json()
    w2_user = next(e for e in emps if e["username"] == "waiter2")
    tr = client.patch(
        f"/api/tables/{table['id']}/transfer",
        json={"target_waiter_id": w2_user["user_id"]},
        headers=_auth(toks["waiter"]),
    )
    assert tr.status_code == 200

    # Now unread notification moved to waiter2 and waiter2 CAN mark SERVED!
    w2_notifs_after = client.get("/api/notifications", headers=_auth(toks["waiter2"])).json()
    assert any(n["related_entity_id"] == order_id for n in w2_notifs_after)
    auth_serve = client.patch(f"/api/orders/{order_id}/status", json={"status": "SERVED"}, headers=_auth(toks["waiter2"]))
    assert auth_serve.status_code == 200
    assert auth_serve.json()["status"] == "SERVED"


def test_06_07_unavailable_partial_cancellation_and_rejected_items(isolated_client):
    client, _ = isolated_client
    toks = _login_tokens(client)
    menu = _menu_by_code(client, toks["waiter"])
    _, sess_id = _open_table_session(client, toks["waiter"], "04")

    md = menu["SB003"]  # 11000
    cb = menu["CB001"]  # 25000
    sl = menu["BV002"]  # 9000

    order_res = client.post(
        "/api/orders/confirm",
        json={
            "session_id": sess_id,
            "idempotency_key": f"mix-{uuid.uuid4()}",
            "items": [
                {"menu_item_id": md["id"], "quantity": 1, "customizations": []},
                {"menu_item_id": cb["id"], "quantity": 1, "customizations": []},
                {"menu_item_id": sl["id"], "quantity": 1, "customizations": []},
            ],
        },
        headers=_auth(toks["waiter"]),
    )
    assert order_res.status_code == 200
    ord_data = order_res.json()["order"]
    assert ord_data["subtotal_paise"] == 45000
    items_by_code = {it["item_code"]: it for it in ord_data["items"]}

    # Mark Chicken Biryani UNAVAILABLE and Sweet Lassi CANCELLED
    u_res = client.patch(
        f"/api/orders/{ord_data['id']}/items/{items_by_code['CB001']['id']}",
        json={"prep_status": "UNAVAILABLE"},
        headers=_auth(toks["kitchen"]),
    )
    assert u_res.status_code == 200
    c_res = client.patch(
        f"/api/orders/{ord_data['id']}/items/{items_by_code['BV002']['id']}",
        json={"prep_status": "CANCELLED"},
        headers=_auth(toks["waiter"]),
    )
    assert c_res.status_code == 200

    # Bulk transition order ACCEPTED -> PREPARING -> READY -> SERVED
    for st in ("ACCEPTED", "PREPARING", "READY", "SERVED"):
        st_res = client.patch(
            f"/api/orders/{ord_data['id']}/status",
            json={"status": st},
            headers=_auth(toks["kitchen"] if st != "SERVED" else toks["waiter"]),
        )
        assert st_res.status_code == 200

    orders_list = client.get(f"/api/orders?session_id={sess_id}", headers=_auth(toks["waiter"])).json()
    final_ord = next(o for o in orders_list if o["id"] == ord_data["id"])
    final_items = {it["item_code"]: it for it in final_ord["items"]}
    # Terminal/excluded states preserved!
    assert final_items["CB001"]["prep_status"] == "UNAVAILABLE"
    assert final_items["CB001"]["is_billable"] is False
    assert final_items["BV002"]["prep_status"] == "CANCELLED"
    assert final_items["BV002"]["is_billable"] is False
    assert final_items["SB003"]["prep_status"] == "SERVED"
    assert final_items["SB003"]["is_billable"] is True
    assert final_ord["subtotal_paise"] == 11000

    # Rejected second round must also contribute 0 paise
    r2 = client.post(
        "/api/orders/confirm",
        json={
            "session_id": sess_id,
            "idempotency_key": f"rej-{uuid.uuid4()}",
            "items": [{"menu_item_id": md["id"], "quantity": 2, "customizations": []}],
        },
        headers=_auth(toks["waiter"]),
    )
    rej = client.patch(f"/api/orders/{r2.json()['order']['id']}/status", json={"status": "REJECTED"}, headers=_auth(toks["kitchen"]))
    assert rej.status_code == 200
    assert rej.json()["status"] == "REJECTED"

    bill = client.post("/api/bills/generate", json={"session_id": sess_id}, headers=_auth(toks["cashier"]))
    assert bill.status_code == 200
    assert bill.json()["total_paise"] == 11000


def test_08_to_15_billing_staleness_payment_reconciliation_and_closure(isolated_client):
    client, _ = isolated_client
    toks = _login_tokens(client)
    menu = _menu_by_code(client, toks["waiter"])
    table, sess_id = _open_table_session(client, toks["waiter"], "05")

    md = menu["SB003"]  # 11000
    cb = menu["CB001"]  # 25000

    # Round 1: Masala Dosa Rs 110, served
    o1 = client.post(
        "/api/orders/confirm",
        json={
            "session_id": sess_id,
            "idempotency_key": f"b1-{uuid.uuid4()}",
            "items": [{"menu_item_id": md["id"], "quantity": 1, "customizations": []}],
        },
        headers=_auth(toks["waiter"]),
    ).json()["order"]
    for st in ("ACCEPTED", "PREPARING", "READY", "SERVED"):
        client.patch(
            f"/api/orders/{o1['id']}/status",
            json={"status": st},
            headers=_auth(toks["kitchen"] if st != "SERVED" else toks["waiter"]),
        )

    # Bill v1 for Rs 110 + pay Rs 110
    b1 = client.post("/api/bills/generate", json={"session_id": sess_id}, headers=_auth(toks["cashier"])).json()
    assert b1["version"] == 1
    assert b1["total_paise"] == 11000

    p1 = client.post(
        "/api/payments",
        json={
            "bill_id": b1["id"],
            "method": "CASH",
            "amount_paise": 11000,
            "idempotency_key": f"pay1-{uuid.uuid4()}",
            "bill_version": 1,
        },
        headers=_auth(toks["cashier"]),
    ).json()
    assert p1["bill"]["paid_paise"] == 11000
    assert p1["bill"]["status"] == "PAID"

    # Late addition: Round 2 Chicken Biryani Rs 250!
    o2 = client.post(
        "/api/orders/confirm",
        json={
            "session_id": sess_id,
            "idempotency_key": f"b2-{uuid.uuid4()}",
            "items": [{"menu_item_id": cb["id"], "quantity": 1, "customizations": []}],
        },
        headers=_auth(toks["waiter"]),
    ).json()["order"]

    # Closure MUST be blocked while order active & bill stale
    close_blocked_active = client.post(f"/api/sessions/{sess_id}/close", headers=_auth(toks["cashier"]))
    assert close_blocked_active.status_code == 409

    for st in ("ACCEPTED", "PREPARING", "READY", "SERVED"):
        client.patch(
            f"/api/orders/{o2['id']}/status",
            json={"status": st},
            headers=_auth(toks["kitchen"] if st != "SERVED" else toks["waiter"]),
        )

    # Stale bill payment & closure MUST be blocked
    stale_pay = client.post(
        "/api/payments",
        json={
            "bill_id": b1["id"],
            "method": "CARD",
            "amount_paise": 25000,
            "idempotency_key": f"pay-stale-{uuid.uuid4()}",
            "bill_version": 1,
        },
        headers=_auth(toks["cashier"]),
    )
    assert stale_pay.status_code == 409
    close_blocked_stale = client.post(f"/api/sessions/{sess_id}/close", headers=_auth(toks["cashier"]))
    assert close_blocked_stale.status_code == 409

    # Regenerate bill -> v2 Total Rs 360, Paid Rs 110 preserved, Remaining Rs 250!
    b2 = client.post("/api/bills/generate", json={"session_id": sess_id}, headers=_auth(toks["cashier"])).json()
    assert b2["version"] == 2
    assert b2["is_stale"] is False
    assert b2["total_paise"] == 36000
    assert b2["paid_paise"] == 11000
    assert b2["remaining_paise"] == 25000

    # Outdated bill_version rejected
    wrong_ver = client.post(
        "/api/payments",
        json={
            "bill_id": b2["id"],
            "method": "CARD",
            "amount_paise": 25000,
            "idempotency_key": f"pay-v1-{uuid.uuid4()}",
            "bill_version": 1,
        },
        headers=_auth(toks["cashier"]),
    )
    assert wrong_ver.status_code == 409

    # Pending UPI payment (Rs 150) verified as SUCCEEDED -> reconciles immediately!
    p_upi = client.post(
        "/api/payments",
        json={
            "bill_id": b2["id"],
            "method": "UPI",
            "amount_paise": 15000,
            "idempotency_key": f"upi-{uuid.uuid4()}",
            "simulate_outcome": "PENDING",
            "bill_version": 2,
        },
        headers=_auth(toks["cashier"]),
    ).json()
    assert p_upi["status"] == "PENDING"
    assert p_upi["bill"]["paid_paise"] == 11000

    # Closure blocked while payment pending & remaining > 0
    assert client.post(f"/api/sessions/{sess_id}/close", headers=_auth(toks["cashier"])).status_code == 409

    v_res = client.post(
        "/api/payments/verify",
        json={"payment_id": p_upi["payment_id"], "outcome": "SUCCEEDED"},
        headers=_auth(toks["cashier"]),
    ).json()
    assert v_res["status"] == "SUCCEEDED"
    assert v_res["bill"]["paid_paise"] == 26000
    assert v_res["bill"]["remaining_paise"] == 10000
    assert v_res["bill"]["status"] == "PARTIALLY_PAID"

    # Duplicate payment verify callback is idempotent & does NOT double-credit
    v_dup = client.post(
        "/api/payments/verify",
        json={"payment_id": p_upi["payment_id"], "outcome": "SUCCEEDED"},
        headers=_auth(toks["cashier"]),
    ).json()
    assert v_dup["duplicate_callback_ignored"] is True
    assert v_dup["bill"]["paid_paise"] == 26000

    # Overpayment prevention -> 400/409
    over = client.post(
        "/api/payments",
        json={
            "bill_id": b2["id"],
            "method": "CARD",
            "amount_paise": 15000,
            "idempotency_key": f"over-{uuid.uuid4()}",
            "bill_version": 2,
        },
        headers=_auth(toks["cashier"]),
    )
    assert over.status_code in (400, 409)

    # Final split payment Rs 100 via CARD
    p_card = client.post(
        "/api/payments",
        json={
            "bill_id": b2["id"],
            "method": "CARD",
            "amount_paise": 10000,
            "idempotency_key": f"card-{uuid.uuid4()}",
            "bill_version": 2,
        },
        headers=_auth(toks["cashier"]),
    ).json()
    assert p_card["bill"]["paid_paise"] == 36000
    assert p_card["bill"]["remaining_paise"] == 0
    assert p_card["bill"]["status"] == "PAID"

    # Close session & verify idempotent repeated closure does not corrupt a new session
    c1 = client.post(f"/api/sessions/{sess_id}/close", headers=_auth(toks["cashier"])).json()
    assert c1["status"] == "CLOSED"
    assert c1["already_closed"] is False

    # Open NEW session on same table
    _, sess2_id = _open_table_session(client, toks["waiter"], "05")

    # Repeated closure request on FIRST session is idempotent and leaves table OCCUPIED for sess2
    c2 = client.post(f"/api/sessions/{sess_id}/close", headers=_auth(toks["cashier"])).json()
    assert c2["already_closed"] is True
    assert c2["ended_at"] == c1["ended_at"]

    tables_after = client.get("/api/tables", headers=_auth(toks["waiter"])).json()
    t5 = next(t for t in tables_after if t["table_number"] == "05")
    assert t5["status"] == "OCCUPIED"
    assert t5["active_session"]["id"] == sess2_id

    # Empty session explicit cancellation
    cancel_empty = client.post(f"/api/sessions/{sess2_id}/cancel", json={"reason": "GUEST_LEFT"}, headers=_auth(toks["waiter"]))
    assert cancel_empty.status_code == 200
    assert cancel_empty.json()["status"] == "CLOSED"


def test_16_kitchen_utc_timestamps_and_18_recording_consent(isolated_client):
    client, _ = isolated_client
    toks = _login_tokens(client)
    menu = _menu_by_code(client, toks["waiter"])
    _, sess_id = _open_table_session(client, toks["waiter"], "06", grant_consent=False)

    # New session starts PENDING
    tables = client.get("/api/tables", headers=_auth(toks["waiter"])).json()
    t6 = next(t for t in tables if t["table_number"] == "06")
    assert t6["active_session"]["consent_status"] == "PENDING"

    # Voice extraction & audio STT blocked with 403 while consent PENDING
    voice_blocked = client.post(
        "/api/orders/extract",
        json={"session_id": sess_id, "transcript": "One masala dosa", "language": "en", "source": "voice"},
        headers=_auth(toks["waiter"]),
    )
    assert voice_blocked.status_code == 403

    wav_blocked = client.post(
        "/api/audio/process",
        files={"file": ("clip.wav", _make_wav(), "audio/wav")},
        data={"session_id": sess_id, "run_stt": "true"},
        headers=_auth(toks["waiter"]),
    )
    assert wav_blocked.status_code == 403

    # Manual ordering works even before/without consent
    r1 = client.post(
        "/api/orders/confirm",
        json={
            "session_id": sess_id,
            "idempotency_key": f"utc-{uuid.uuid4()}",
            "items": [{"menu_item_id": menu["SB003"]["id"], "quantity": 1, "customizations": []}],
        },
        headers=_auth(toks["waiter"]),
    ).json()["order"]

    # Explicit UTC offset in timestamp & elapsed time < 1 minute (never 330m!)
    assert r1["created_at"].endswith("+00:00") or r1["created_at"].endswith("Z")
    created_dt = datetime.fromisoformat(r1["created_at"])
    elapsed_sec = (datetime.now(timezone.utc) - created_dt).total_seconds()
    assert 0 <= elapsed_sec < 60

    # Grant consent -> voice extract succeeds, then withdraw -> blocked + transcript delete works
    g_res = client.post(f"/api/sessions/{sess_id}/consent", json={"granted": True}, headers=_auth(toks["waiter"]))
    assert g_res.status_code == 200 and g_res.json()["consent_status"] == "GRANTED"

    voice_ok = client.post(
        "/api/orders/extract",
        json={"session_id": sess_id, "transcript": "One masala dosa", "language": "en", "source": "voice"},
        headers=_auth(toks["waiter"]),
    )
    assert voice_ok.status_code == 200

    # Withdraw consent
    w_res = client.post(f"/api/sessions/{sess_id}/consent", json={"granted": False}, headers=_auth(toks["waiter"]))
    assert w_res.status_code == 200 and w_res.json()["consent_status"] == "REFUSED"
    assert client.post(
        "/api/orders/extract",
        json={"session_id": sess_id, "transcript": "One masala dosa", "language": "en", "source": "voice"},
        headers=_auth(toks["waiter"]),
    ).status_code == 403

    # Transcript deletion endpoint
    del_res = client.delete(f"/api/privacy/sessions/{sess_id}/transcripts", headers=_auth(toks["manager"]))
    assert del_res.status_code == 200


@pytest.mark.parametrize(
    "transcript,language,expected_pairs,expected_total",
    [
        # 19-22: Telugu, Hindi, English, Mixed
        ("ఒక మసాలా దోస, రెండు లస్సీలు.", "te", [("SB003", 1, ()), ("BV002", 2, ())], 29000),
        ("రెండు ప్లేట్లు ఇడ్లీ, ఒక లస్సీ.", "te", [("SB001", 2, ()), ("BV002", 1, ())], 21000),
        ("ఒక మసాలా దోస, రెండు ఇడ్లీలు, ఒక లస్సీ.", "te", [("SB003", 1, ()), ("SB001", 2, ()), ("BV002", 1, ())], 32000),
        # 23: Corrections
        ("One masala dosa, sorry, make that two masala dosas.", "en", [("SB003", 2, ())], 22000),
        ("Two chicken biryanis, actually make it three.", "en", [("CB001", 3, ())], 75000),
        ("Two masala dosas, make that one.", "en", [("SB003", 1, ())], 11000),
        ("Two lassis. Actually cancel one.", "en", [("BV002", 1, ())], 9000),
        ("One masala dosa and one more masala dosa.", "en", [("SB003", 2, ())], 22000),
        # 24: Waiter readback deduplication
        (
            "చెప్పండి సార్ మీకు ఏం కావాలి?\n"
            "మాకు ఒక ప్లేట్ ఇడ్లీ తీసుకోండి మరియు ఒక మసాలా దోస.\n"
            "ఆ మసాలా దోసలో ఆనియన్స్ కొంచెం తక్కువ వేయండి\n"
            "అండ్ ఒక లస్సీ.\n"
            "ఓకే సార్ ఫైనల్గా ఒక మసాలా దోస,\n"
            "ఒక ప్లేట్ ఇడ్లీ, ఒక లస్సీ.\n"
            "మసాలా దోసలో కొంచెం ఆనియన్స్ తక్కువ.\n"
            "ఓకే అంతే కదా సార్?\n"
            "యా అంతే థ్యాంక్ యూ సార్.",
            "te",
            [("SB001", 1, ()), ("SB003", 1, ("Less onions",)), ("BV002", 1, ())],
            26000,
        ),
        # 25: Item-specific customizations
        (
            "Two chicken biryanis, one less spicy and the other extra spicy.",
            "en",
            [("CB001", 1, ("Less spicy",)), ("CB001", 1, ("Extra spicy",))],
            50000,
        ),
        (
            "రెండు మసాలా దోసలు, ఒకటి ఉల్లిపాయలు లేకుండా, ఇంకొకటి ఎక్కువ ఉల్లిపాయలతో.",
            "te",
            [("SB003", 1, ("No onions",)), ("SB003", 1, ("Extra onions",))],
            22000,
        ),
    ],
)
def test_19_to_25_multilingual_order_extraction(isolated_client, transcript, language, expected_pairs, expected_total):
    client, _ = isolated_client
    toks = _login_tokens(client)
    _, sess_id = _open_table_session(client, toks["waiter"], "07", grant_consent=True)
    res = client.post(
        "/api/orders/extract",
        json={"session_id": sess_id, "transcript": transcript, "language": language, "source": "voice"},
        headers=_auth(toks["waiter"]),
    )
    assert res.status_code == 200, res.text
    data = res.json()
    actual = sorted(
        (
            it["item_code"],
            it["quantity"],
            tuple(
                sorted(
                    set(it.get("customizations") or [])
                    | {n.strip() for n in (it.get("notes") or "").split(";") if n.strip()}
                )
            ),
        )
        for it in data["items"]
    )
    assert actual == sorted(expected_pairs)
    assert data["estimated_total_paise"] == expected_total


def test_26_and_27_sentiment_and_dashboard_consistency(isolated_client):
    client, iso_session_maker = isolated_client
    toks = _login_tokens(client)

    # 26: Multi-aspect sentiment analysis & rating separation
    async def _run_sent():
        async with iso_session_maker() as db:
            return await analyze_feedback_sentiment(
                db,
                restaurant_id="nonexistent-test",
                session_id=None,
                original_text="The food was delicious but too spicy. The waiter was friendly, but the service took too long. The ambience could be improved.",
                language="en",
                rating=None,
            )

    sent = asyncio.run(_run_sent())
    aspects = {a["category"]: a["sentiment"] for a in sent["aspects"]}
    assert aspects["food_quality"] == "positive"
    assert aspects["spice_preference"] == "negative"
    assert aspects["staff_behaviour"] == "positive"
    assert aspects["service_speed"] == "negative"
    assert aspects["ambience"] == "needs_improvement"
    assert sent["overall_sentiment"] == "mixed"
    assert sent["requires_manager_review"] is True
    assert all("supporting_text" in a and a["supporting_text"] for a in sent["aspects"])

    # Submit feedback with no numerical customer rating & ensure dashboard pending_review_count reconciles
    _, sess_id = _open_table_session(client, toks["waiter"], "08")
    tables = client.get("/api/tables", headers=_auth(toks["waiter"])).json()
    t8 = next(t for t in tables if t["table_number"] == "08")
    fb_res = client.post(
        f"/api/feedback/public/{t8['active_session']['feedback_token']}",
        json={
            "original_text": "The food was delicious but too spicy. The service took too long.",
            "language": "en",
        },
    )
    assert fb_res.status_code == 200

    fb_dash = client.get("/api/analytics/feedback?days=7", headers=_auth(toks["manager"])).json()
    fb_list = client.get("/api/feedback", headers=_auth(toks["manager"])).json()
    actual_flagged = sum(1 for f in fb_list if f["requires_manager_review"])
    assert fb_dash["pending_review_count"] == actual_flagged
    assert actual_flagged >= 1
    assert "customer_average_rating" in fb_dash
    assert "estimated_average_rating" in fb_dash

    ov = client.get("/api/analytics/overview?days=7", headers=_auth(toks["manager"])).json()
    assert ov["pending_review_count"] == actual_flagged

    svc = client.get("/api/analytics/service?days=7", headers=_auth(toks["manager"])).json()
    for key in (
        "avg_accept_minutes",
        "avg_prep_minutes",
        "avg_ready_to_served_minutes",
        "avg_total_fulfillment_minutes",
        "timing_definitions",
        "timing_sample_sizes",
    ):
        assert key in svc


def test_28_alembic_migrations_blank_and_v1_0_upgrade_preserve_data(tmp_path: Path):
    py_exe = sys.executable

    # Case A: Alembic upgrade head on completely blank temporary SQLite DB
    blank_db = tmp_path / "blank_alembic.db"
    env = os.environ.copy()
    env["DATABASE_URL"] = f"sqlite+aiosqlite:///{blank_db.as_posix()}"
    env["DATABASE_SYNC_URL"] = f"sqlite:///{blank_db.as_posix()}"
    env["PYTHONPATH"] = f"{BACKEND_DIR};{BACKEND_DIR / '.pylibs'}"

    res_blank = subprocess.run(
        [py_exe, "-m", "alembic", "upgrade", "head"],
        cwd=str(BACKEND_DIR),
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert res_blank.returncode == 0, res_blank.stderr + res_blank.stdout
    con = sqlite3.connect(str(blank_db))
    tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    con.close()
    assert {"restaurants", "orders", "bills", "payments", "service_sessions", "alembic_version"}.issubset(tables)

    # Case B: Simulated existing v1.0 DB missing v1.1 columns preserves existing rows
    legacy_db = tmp_path / "legacy_v1_0.db"
    con_leg = sqlite3.connect(str(legacy_db))
    con_leg.executescript(
        """
        CREATE TABLE restaurants (id TEXT PRIMARY KEY, name TEXT NOT NULL, slug TEXT UNIQUE NOT NULL);
        CREATE TABLE restaurant_settings (id TEXT PRIMARY KEY, restaurant_id TEXT UNIQUE NOT NULL);
        CREATE TABLE service_sessions (id TEXT PRIMARY KEY, restaurant_id TEXT NOT NULL, outlet_id TEXT NOT NULL, table_id TEXT NOT NULL, status TEXT NOT NULL, started_at TEXT NOT NULL);
        CREATE TABLE orders (id TEXT PRIMARY KEY, order_number TEXT UNIQUE NOT NULL, restaurant_id TEXT NOT NULL, outlet_id TEXT NOT NULL, session_id TEXT NOT NULL, table_id TEXT NOT NULL, waiter_id TEXT NOT NULL, idempotency_key TEXT UNIQUE NOT NULL, round_number INTEGER NOT NULL);
        CREATE TABLE bills (id TEXT PRIMARY KEY, bill_number TEXT UNIQUE NOT NULL, restaurant_id TEXT NOT NULL, outlet_id TEXT NOT NULL, session_id TEXT NOT NULL, table_id TEXT NOT NULL);
        CREATE TABLE payments (id TEXT PRIMARY KEY, payment_reference TEXT UNIQUE NOT NULL, idempotency_key TEXT UNIQUE NOT NULL, restaurant_id TEXT NOT NULL, outlet_id TEXT NOT NULL, bill_id TEXT NOT NULL, session_id TEXT NOT NULL, method TEXT NOT NULL, amount_paise INTEGER NOT NULL);
        INSERT INTO restaurants (id, name, slug) VALUES ('r1', 'Legacy Kitchen', 'legacy-kitchen');
        INSERT INTO restaurant_settings (id, restaurant_id) VALUES ('s1', 'r1');
        """
    )
    con_leg.commit()
    con_leg.close()

    env["DATABASE_URL"] = f"sqlite+aiosqlite:///{legacy_db.as_posix()}"
    env["DATABASE_SYNC_URL"] = f"sqlite:///{legacy_db.as_posix()}"
    res_up = subprocess.run(
        [py_exe, "-m", "alembic", "upgrade", "head"],
        cwd=str(BACKEND_DIR),
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert res_up.returncode == 0, res_up.stderr + res_up.stdout

    con_after = sqlite3.connect(str(legacy_db))
    row = con_after.execute("SELECT name, slug FROM restaurants WHERE id='r1'").fetchone()
    bill_cols = {r[1] for r in con_after.execute("PRAGMA table_info(bills)").fetchall()}
    order_cols = {r[1] for r in con_after.execute("PRAGMA table_info(orders)").fetchall()}
    con_after.close()
    assert row == ("Legacy Kitchen", "legacy-kitchen")
    assert {"version", "is_stale", "stale_reason", "orders_fingerprint"}.issubset(bill_cols)
    assert "payload_hash" in order_cols
