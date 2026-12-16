import asyncio
import shutil
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.api import hardware as hardware_api
from app.database import session as db_session_mod
from app.database.seed import seed_database
from app.database.session import Base, get_db
from app.main import app
from app.models import Restaurant, RestaurantSettings, User


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture(scope="module")
def seeded_hardware_template_db(tmp_path_factory) -> Path:
    tpl_dir = tmp_path_factory.mktemp("neuaura_hw_tpl")
    tpl_file = tpl_dir / "template_hw.db"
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
def isolated_hw_client(tmp_path: Path, seeded_hardware_template_db: Path, monkeypatch):
    db_file = tmp_path / "isolated_hw.db"
    shutil.copyfile(seeded_hardware_template_db, db_file)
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
    monkeypatch.setattr(hardware_api, "latest_transcript", None)
    monkeypatch.setenv("NEUAURA_HARDWARE_DEMO_TOKEN", "hw-secret-demo-token")
    app.dependency_overrides[get_db] = _override_get_db

    with TestClient(app) as client:
        yield client, iso_session_maker

    app.dependency_overrides.clear()
    asyncio.run(iso_engine.dispose())


def _demo_login(client: TestClient, username: str) -> str:
    resp = client.post("/api/auth/demo-login", json={"username": username})
    assert resp.status_code == 200, resp.text
    return resp.json()["access_token"]


def test_hardware_post_and_waiter_auth_scoping(isolated_hw_client):
    client, session_maker = isolated_hw_client

    # 1. Existing hardware POST/GET endpoints still require x-hardware-token
    no_tok = client.post(
        "/api/hardware/transcript",
        json={"device_id": "NEUAURA-001", "transcript": "Two masala dosa", "language": "en-IN"},
    )
    assert no_tok.status_code == 401

    bad_tok = client.get("/api/hardware/transcript", headers={"x-hardware-token": "wrong"})
    assert bad_tok.status_code == 401

    # 2. Waiter endpoint requires staff auth (not hardware token)
    unauth_waiter = client.get("/api/hardware/waiter/transcript")
    assert unauth_waiter.status_code == 401

    # 3. Designated demo waiter can access even before any transcript arrives
    waiter_token = _demo_login(client, "waiter")
    initial = client.get("/api/hardware/waiter/transcript", headers=_auth(waiter_token))
    assert initial.status_code == 200
    assert initial.json() == {"success": True, "data": None}

    # 4. Other staff roles and non-designated waiters are restricted (403)
    for other_username in ("waiter2", "kitchen", "cashier", "manager", "owner"):
        other_token = _demo_login(client, other_username)
        denied = client.get("/api/hardware/waiter/transcript", headers=_auth(other_token))
        assert denied.status_code == 403, f"Expected 403 for {other_username}, got {denied.status_code}"

    # 5. Waiter from a different restaurant is also restricted (403)
    async def _create_other_restaurant_waiter() -> str:
        from app.authentication.security import create_access_token, hash_password

        async with session_maker() as db:
            other_rest = Restaurant(
                name="Other Restaurant",
                owner_name="Other Owner",
                city="Hyderabad",
                onboarding_completed=True,
                onboarding_step=5,
            )
            db.add(other_rest)
            await db.flush()
            db.add(RestaurantSettings(restaurant_id=other_rest.id))
            other_user = User(
                restaurant_id=other_rest.id,
                username="waiter_other",
                email="other_waiter@example.com",
                full_name="Other Waiter",
                password_hash=hash_password("Waiter@123"),
                role="waiter",
                preferred_language="en",
                is_active=True,
                is_demo_user=True,
            )
            db.add(other_user)
            await db.commit()
            return create_access_token(other_user)

    other_rest_token = asyncio.run(_create_other_restaurant_waiter())
    other_rest_resp = client.get("/api/hardware/waiter/transcript", headers=_auth(other_rest_token))
    assert other_rest_resp.status_code == 403

    # 6. ESP32 POST succeeds and authenticated demo waiter retrieves it without x-hardware-token
    posted = client.post(
        "/api/hardware/transcript",
        headers={"x-hardware-token": "hw-secret-demo-token"},
        json={
            "device_id": "NEUAURA-001",
            "transcript": "Hello sir, two chicken biryani please",
            "language": "en-IN",
        },
    )
    assert posted.status_code == 200
    posted_data = posted.json()["data"]
    assert posted_data["device_id"] == "NEUAURA-001"
    assert posted_data["source"] == "wearable"

    fetched = client.get("/api/hardware/waiter/transcript", headers=_auth(waiter_token))
    assert fetched.status_code == 200
    assert fetched.json()["data"]["id"] == posted_data["id"]
    assert fetched.json()["data"]["transcript"] == "Hello sir, two chicken biryani please"
    assert fetched.json()["data"]["language"] == "en-IN"


@pytest.mark.parametrize(
    "lang,transcript,expected_code,expected_qty",
    [
        ("en", "Two chicken biryani please", "CB001", 2),
        ("te", "రెండు మసాలా దోసలు", "SB003", 2),
        ("hi", "दो चिकन बिरयानी", "CB001", 2),
    ],
)
def test_wearable_multilingual_extract_confirm_and_kitchen_workflow(
    isolated_hw_client, lang: str, transcript: str, expected_code: str, expected_qty: int
):
    client, _ = isolated_hw_client
    waiter_token = _demo_login(client, "waiter")
    kitchen_token = _demo_login(client, "kitchen")

    tables = client.get("/api/tables", headers=_auth(waiter_token)).json()
    table = next(t for t in tables if not t.get("active_session"))

    sess_resp = client.post(
        "/api/sessions",
        headers=_auth(waiter_token),
        json={"table_id": table["id"], "customer_count": 2},
    )
    assert sess_resp.status_code == 200
    session_id = sess_resp.json()["id"]

    # Missing consent blocks wearable extraction
    blocked = client.post(
        "/api/orders/extract",
        headers=_auth(waiter_token),
        json={
            "session_id": session_id,
            "transcript": transcript,
            "language": lang,
            "source": "wearable",
        },
    )
    assert blocked.status_code == 403

    # Grant consent
    consent = client.post(
        f"/api/sessions/{session_id}/consent",
        headers=_auth(waiter_token),
        json={"granted": True, "method": "waiter_prompt"},
    )
    assert consent.status_code == 200

    # ESP32 posts transcript
    hw_post = client.post(
        "/api/hardware/transcript",
        headers={"x-hardware-token": "hw-secret-demo-token"},
        json={"device_id": "NEUAURA-001", "transcript": transcript, "language": f"{lang}-IN"},
    )
    assert hw_post.status_code == 200
    hw_data = client.get("/api/hardware/waiter/transcript", headers=_auth(waiter_token)).json()["data"]
    assert hw_data["transcript"] == transcript

    # Waiter extracts order from wearable transcript
    extracted = client.post(
        "/api/orders/extract",
        headers=_auth(waiter_token),
        json={
            "session_id": session_id,
            "transcript": hw_data["transcript"],
            "language": lang,
            "source": "wearable",
        },
    )
    assert extracted.status_code == 200, extracted.text
    ex_body = extracted.json()
    matched = [it for it in ex_body["items"] if it["item_code"] == expected_code]
    assert matched, f"Expected {expected_code} in {ex_body['items']}"
    assert matched[0]["quantity"] == expected_qty

    # Waiter confirms order -> sent to kitchen
    confirm = client.post(
        "/api/orders/confirm",
        headers=_auth(waiter_token),
        json={
            "session_id": session_id,
            "draft_id": ex_body["draft_id"],
            "idempotency_key": f"hw-test-{lang}-{session_id}",
            "items": [
                {
                    "menu_item_id": it["menu_item_id"],
                    "quantity": it["quantity"],
                    "customizations": it.get("customizations", []),
                    "notes": it.get("notes", ""),
                }
                for it in ex_body["items"]
            ],
            "original_transcript": hw_data["transcript"],
        },
    )
    assert confirm.status_code == 200, confirm.text
    order_id = confirm.json()["order"]["id"]

    # Kitchen receives and processes the order
    k_orders = client.get("/api/orders", headers=_auth(kitchen_token)).json()
    assert any(o["id"] == order_id for o in k_orders)
    for next_status in ("ACCEPTED", "PREPARING", "READY"):
        st = client.patch(
            f"/api/orders/{order_id}/status",
            headers=_auth(kitchen_token),
            json={"status": next_status},
        )
        assert st.status_code == 200, st.text
        assert st.json()["status"] == next_status

    served = client.patch(
        f"/api/orders/{order_id}/status",
        headers=_auth(waiter_token),
        json={"status": "SERVED"},
    )
    assert served.status_code == 200
    assert served.json()["status"] == "SERVED"
