import json
import struct
from typing import Optional

from fastapi import APIRouter, WebSocket, WebSocketDisconnect, Query

from app.authentication.security import decode_access_token, decode_device_token
from app.realtime.ws_manager import ws_manager

router = APIRouter(tags=["WebSockets"])


def _extract_ws_scope(token: Optional[str], device_token: Optional[str]) -> tuple[Optional[str], Optional[str], Optional[str]]:
    restaurant_id = None
    user_id = None
    device_code = None
    if token:
        try:
            payload = decode_access_token(token)
            restaurant_id = payload.get("restaurant_id")
            user_id = payload.get("sub")
        except Exception:
            pass
    if device_token:
        try:
            d_payload = decode_device_token(device_token)
            restaurant_id = d_payload.get("restaurant_id") or restaurant_id
            device_code = d_payload.get("device_code")
        except Exception:
            pass
    return restaurant_id, user_id, device_code


async def _handle_channel(
    websocket: WebSocket,
    channel: str,
    token: Optional[str] = None,
    device_token: Optional[str] = None,
    device_code: Optional[str] = None,
    session_id: Optional[str] = None,
):
    rest_id, user_id, token_dev_code = _extract_ws_scope(token, device_token)
    eff_device_code = device_code or token_dev_code
    conn = await ws_manager.connect(
        websocket,
        channel,
        restaurant_id=rest_id,
        user_id=user_id,
        device_code=eff_device_code,
        session_id=session_id,
    )
    await websocket.send_json({"event": "CONNECTED", "channel": channel, "device_code": eff_device_code})
    try:
        while True:
            message = await websocket.receive()
            if message["type"] == "websocket.disconnect":
                break
            if "bytes" in message and message["bytes"] is not None:
                raw = message["bytes"]
                seq = struct.unpack("<I", raw[:4])[0] if len(raw) >= 4 else 0
                pcm_len = max(0, len(raw) - 4)
                await websocket.send_json({"event": "AUDIO_ACK", "seq": seq, "bytes": pcm_len})
                await ws_manager.broadcast(
                    "audio",
                    "AUDIO_FRAME_RECEIVED",
                    {"device_code": eff_device_code, "seq": seq, "bytes": pcm_len},
                    restaurant_id=rest_id,
                )
            elif "text" in message and message["text"] is not None:
                try:
                    data = json.loads(message["text"])
                except Exception:
                    data = {"raw": message["text"]}
                msg_type = data.get("type", "PING")
                if msg_type == "PING":
                    await websocket.send_json({"event": "PONG"})
                else:
                    await ws_manager.broadcast(
                        channel,
                        msg_type,
                        data,
                        restaurant_id=rest_id,
                        device_code=eff_device_code,
                    )
    except WebSocketDisconnect:
        pass
    finally:
        ws_manager.disconnect(conn)


@router.websocket("/ws/device")
async def ws_device(
    websocket: WebSocket,
    token: Optional[str] = Query(default=None),
    device_token: Optional[str] = Query(default=None),
    device_code: Optional[str] = Query(default=None),
):
    await _handle_channel(websocket, "device", token=token, device_token=device_token, device_code=device_code)


@router.websocket("/ws/audio")
async def ws_audio(websocket: WebSocket, token: Optional[str] = Query(default=None), session_id: Optional[str] = Query(default=None)):
    await _handle_channel(websocket, "audio", token=token, session_id=session_id)


@router.websocket("/ws/waiter")
async def ws_waiter(websocket: WebSocket, token: Optional[str] = Query(default=None)):
    await _handle_channel(websocket, "waiter", token=token)


@router.websocket("/ws/kitchen")
async def ws_kitchen(websocket: WebSocket, token: Optional[str] = Query(default=None)):
    await _handle_channel(websocket, "kitchen", token=token)


@router.websocket("/ws/notifications")
async def ws_notifications(websocket: WebSocket, token: Optional[str] = Query(default=None)):
    await _handle_channel(websocket, "notifications", token=token)


@router.websocket("/ws/management")
async def ws_management(websocket: WebSocket, token: Optional[str] = Query(default=None)):
    await _handle_channel(websocket, "management", token=token)
