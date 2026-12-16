import struct
import uuid

from fastapi.testclient import TestClient

from app.main import app


def test_websocket_channels_and_binary_audio_ack():
    with TestClient(app) as client:
        waiter_token = client.post("/api/auth/demo-login", json={"username": "waiter"}).json()["access_token"]
        kitchen_token = client.post("/api/auth/demo-login", json={"username": "kitchen"}).json()["access_token"]

        # Pair NEU-001 and receive device_token
        pair = client.post(
            "/api/devices/pair",
            json={"device_code": "NEU-001", "pairing_code": "1001"},
            headers={"Authorization": f"Bearer {waiter_token}"},
        ).json()
        dev_token = pair["device_token"]

        # Test /ws/device binary PCM audio frame + sequence acknowledgement
        with client.websocket_connect(f"/ws/device?device_token={dev_token}") as ws_dev:
            conn_msg = ws_dev.receive_json()
            assert conn_msg["event"] == "CONNECTED"
            assert conn_msg["device_code"] == "NEU-001"

            seq = 42
            pcm_payload = b"\x00\x01" * 320
            ws_dev.send_bytes(struct.pack("<I", seq) + pcm_payload)
            ack = ws_dev.receive_json()
            assert ack["event"] == "AUDIO_ACK"
            assert ack["seq"] == 42
            assert ack["bytes"] == 640

            ws_dev.send_json({"type": "PING"})
            assert ws_dev.receive_json()["event"] == "PONG"

        # Test /ws/kitchen receives ORDER_CREATED when waiter confirms an order
        with client.websocket_connect(f"/ws/kitchen?token={kitchen_token}") as ws_kds:
            assert ws_kds.receive_json()["event"] == "CONNECTED"
            tables = client.get("/api/tables", headers={"Authorization": f"Bearer {waiter_token}"}).json()
            t03 = next(t for t in tables if t["table_number"] == "03")
            sess = client.post(
                "/api/sessions",
                json={"table_id": t03["id"], "customer_count": 2},
                headers={"Authorization": f"Bearer {waiter_token}"},
            ).json()
            menu = client.get("/api/menu", headers={"Authorization": f"Bearer {waiter_token}"}).json()["items"]
            cb = next(m for m in menu if m["item_code"] == "CB001")
            client.post(
                "/api/orders/confirm",
                json={
                    "session_id": sess["id"],
                    "idempotency_key": f"ws-test-{uuid.uuid4()}",
                    "items": [{"menu_item_id": cb["id"], "quantity": 1, "customizations": ["Less spicy"]}],
                },
                headers={"Authorization": f"Bearer {waiter_token}"},
            )
            pushed = ws_kds.receive_json()
            assert pushed["event"] == "ORDER_CREATED"
            assert pushed["data"]["table_number"] == "03"

        # Clean up test transaction state so demo DB starts clean
        mgr_token = client.post("/api/auth/demo-login", json={"username": "manager"}).json()["access_token"]
        client.post("/api/admin/demo/reset-transactions", headers={"Authorization": f"Bearer {mgr_token}"})
