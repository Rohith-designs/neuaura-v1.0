from collections import defaultdict
from datetime import datetime, timezone
from typing import Any, Optional
from fastapi import WebSocket


class ConnectionInfo:
    def __init__(
        self,
        websocket: WebSocket,
        channel: str,
        restaurant_id: Optional[str] = None,
        user_id: Optional[str] = None,
        device_code: Optional[str] = None,
        session_id: Optional[str] = None,
    ):
        self.websocket = websocket
        self.channel = channel
        self.restaurant_id = restaurant_id
        self.user_id = user_id
        self.device_code = device_code
        self.session_id = session_id


class RealtimeManager:
    def __init__(self) -> None:
        self._channels: dict[str, list[ConnectionInfo]] = defaultdict(list)

    async def connect(
        self,
        websocket: WebSocket,
        channel: str,
        *,
        restaurant_id: Optional[str] = None,
        user_id: Optional[str] = None,
        device_code: Optional[str] = None,
        session_id: Optional[str] = None,
    ) -> ConnectionInfo:
        await websocket.accept()
        info = ConnectionInfo(
            websocket=websocket,
            channel=channel,
            restaurant_id=restaurant_id,
            user_id=user_id,
            device_code=device_code,
            session_id=session_id,
        )
        self._channels[channel].append(info)
        return info

    def disconnect(self, info: ConnectionInfo) -> None:
        conns = self._channels.get(info.channel, [])
        if info in conns:
            conns.remove(info)

    async def broadcast(
        self,
        channel: str,
        event: str,
        data: Any,
        *,
        restaurant_id: Optional[str] = None,
        user_id: Optional[str] = None,
        device_code: Optional[str] = None,
    ) -> int:
        conns = list(self._channels.get(channel, []))
        if not conns:
            return 0
        envelope = {
            "event": event,
            "channel": channel,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "data": data,
        }
        sent = 0
        dead: list[ConnectionInfo] = []
        for conn in conns:
            if restaurant_id and conn.restaurant_id and conn.restaurant_id != restaurant_id:
                continue
            if user_id and conn.user_id and conn.user_id != user_id:
                continue
            if device_code and conn.device_code and conn.device_code != device_code:
                continue
            try:
                await conn.websocket.send_json(envelope)
                sent += 1
            except Exception:
                dead.append(conn)
        for conn in dead:
            self.disconnect(conn)
        return sent

    def stats(self) -> dict[str, int]:
        return {ch: len(conns) for ch, conns in self._channels.items()}


ws_manager = RealtimeManager()
