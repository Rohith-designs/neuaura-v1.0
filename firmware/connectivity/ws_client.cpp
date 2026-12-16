#include "ws_client.h"
#include "neuaura_pins.h"
#include "esp_websocket_client.h"
#include "esp_log.h"
#include <cstring>
#include <vector>

namespace neuaura {

static const char* TAG = "NEUAURA_WS";
static esp_websocket_client_handle_t ws_handle = nullptr;
static bool ws_connected = false;

static void ws_event_handler(void*, esp_event_base_t, int32_t event_id, void* event_data) {
    if (event_id == WEBSOCKET_EVENT_CONNECTED) {
        ws_connected = true;
        ESP_LOGI(TAG, "Connected to NEUAURA backend WebSocket");
    } else if (event_id == WEBSOCKET_EVENT_DISCONNECTED) {
        ws_connected = false;
        ESP_LOGW(TAG, "Disconnected; auto-reconnect active");
    } else if (event_id == WEBSOCKET_EVENT_DATA) {
        auto* data = static_cast<esp_websocket_event_data_t*>(event_data);
        if (data->op_code == 0x1 && data->data_len > 0) {
            ESP_LOGI(TAG, "Received JSON command (%d bytes)", data->data_len);
        }
    }
}

bool WearableWsClient::connect(const std::string& ws_url, const std::string& device_token) {
    std::string full_url = ws_url + "?device_token=" + device_token;
    esp_websocket_client_config_t cfg = {};
    cfg.uri = full_url.c_str();
    cfg.reconnect_timeout_ms = 3000;
    cfg.network_timeout_ms = 5000;

    ws_handle = esp_websocket_client_init(&cfg);
    if (!ws_handle) return false;
    esp_websocket_register_events(ws_handle, WEBSOCKET_EVENT_ANY, ws_event_handler, nullptr);
    return esp_websocket_client_start(ws_handle) == ESP_OK;
}

bool WearableWsClient::sendBinaryAudioFrame(const AudioFrame& frame) {
    if (!ws_handle || !ws_connected) return false;
    // Frame format: [4-byte little-endian sequence_num] + [16-bit PCM payload]
    const size_t pcm_bytes = frame.sample_count * sizeof(int16_t);
    std::vector<uint8_t> packet(4 + pcm_bytes);
    std::memcpy(packet.data(), &frame.sequence_num, 4);
    std::memcpy(packet.data() + 4, frame.pcm, pcm_bytes);
    int sent = esp_websocket_client_send_bin(ws_handle, reinterpret_cast<const char*>(packet.data()), packet.size(), 500);
    return sent > 0;
}

bool WearableWsClient::sendHeartbeat(int battery_percent, const std::string& state) {
    if (!ws_handle || !ws_connected) return false;
    char json_buf[200];
    snprintf(
        json_buf,
        sizeof(json_buf),
        "{\"type\":\"HEARTBEAT\",\"firmware\":\"%s\",\"battery_percent\":%d,\"state\":\"%s\"}",
        NEUAURA_FW_VERSION,
        battery_percent,
        state.c_str()
    );
    return esp_websocket_client_send_text(ws_handle, json_buf, strlen(json_buf), 500) > 0;
}

bool WearableWsClient::isConnected() const {
    return ws_connected;
}

void WearableWsClient::disconnect() {
    if (ws_handle) {
        esp_websocket_client_stop(ws_handle);
        esp_websocket_client_destroy(ws_handle);
        ws_handle = nullptr;
    }
    ws_connected = false;
}

} // namespace neuaura
