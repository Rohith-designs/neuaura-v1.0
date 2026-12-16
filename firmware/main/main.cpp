#include "neuaura_pins.h"
#include "i2s_dual_mems.h"
#include "ws_client.h"
#include "button_handler.h"
#include "feedback_io.h"
#include "esp_log.h"
#include "nvs_flash.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

using namespace neuaura;

static const char* TAG = "NEUAURA_ONE";

extern "C" void app_main(void) {
    ESP_ERROR_CHECK(nvs_flash_init());
    ESP_LOGI(TAG, "NEUAURA One Wearable Booting (FW %s)", NEUAURA_FW_VERSION);

    FeedbackIO io;
    io.init();
    io.setLed(LedState::YELLOW);

    ButtonHandler button;
    button.init();

    DualMemsAudio audio;
    if (!audio.init(MicMode::DUAL_STEREO)) {
        ESP_LOGE(TAG, "Dual MEMS I2S init failed");
        io.setLed(LedState::RED);
        io.vibrate(VibrationPattern::THREE_SHORT);
        return;
    }

    WearableWsClient ws;
    // Configure backend WebSocket URL and device JWT token via NVS/provisioning before deployment
    const std::string backend_ws_url = "ws://192.168.1.100:8000/ws/device";
    const std::string device_token = "PROVISION_VIA_PAIRING";
    ws.connect(backend_ws_url, device_token);

    bool recording = false;
    uint32_t seq = 0;
    int tick_counter = 0;

    while (true) {
        ButtonEvent ev = button.poll();
        if (ev == ButtonEvent::SHORT_PRESS) {
            recording = !recording;
            io.setLed(recording ? LedState::BLUE : LedState::GREEN);
            io.vibrate(VibrationPattern::ONE_SHORT);
            ESP_LOGI(TAG, "Recording %s", recording ? "STARTED" : "STOPPED");
        }

        if (recording) {
            AudioFrame frame{};
            if (audio.readNormalizedFrame(frame, seq++)) {
                io.setLed(LedState::BLINKING_BLUE);
                ws.sendBinaryAudioFrame(frame);
            }
        }

        if (++tick_counter >= 500) { // ~5s heartbeat
            tick_counter = 0;
            ws.sendHeartbeat(io.readBatteryPercent(), recording ? "RECORDING" : "CONNECTED");
        }

        vTaskDelay(pdMS_TO_TICKS(10));
    }
}
