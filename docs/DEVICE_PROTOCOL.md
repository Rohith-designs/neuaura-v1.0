# NEUAURA One Device Communication Protocol

## Transport

- **Protocol**: WebSocket (`/ws/device`) over TLS (`wss://`) in production, `ws://` in local dev
- **Auth**: Signed device JWT (`device_token`) issued on registration/pairing via `POST /api/devices/register` or `POST /api/devices/pair`

## Binary Audio Frame Format

- Byte `0..3`: `uint32` little-endian sequence number (`sequence_num`)
- Byte `4..N`: Normalized 16 kHz, 16-bit signed mono PCM samples (`320` samples / `640` bytes per `20 ms` frame)
- Server Response: `{"event": "AUDIO_ACK", "seq": <uint32>, "bytes": <int>}`

## JSON Control & Telemetry Events

- Device → Server: `HEARTBEAT` (`firmware`, `battery_percent`, `state`), `RECORDING_STARTED`, `RECORDING_STOPPED`, `BUTTON_PRESS`
- Server → Device: `DEVICE_PAIRED`, `KITCHEN_NOTIFICATION` (`led_state`, `vibration_pattern`, `message`)

## LED & Haptic Specifications

- **LED**: `GREEN` (Connected/Ready), `BLUE` (Recording), `BLINKING_BLUE` (Transmitting), `YELLOW` (Processing), `PURPLE` (Important Notification), `RED` (Error/Disconnected), `WHITE` (Charging)
- **Vibration**: `ONE_SHORT` (Order Ack), `TWO_SHORT` (Order Ready), `ONE_LONG` (Important Alert), `THREE_SHORT` (Connection Issue)
