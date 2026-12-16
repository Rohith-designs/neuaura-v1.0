#include "i2s_dual_mems.h"
#include "neuaura_pins.h"
#include "driver/i2s_std.h"
#include "esp_timer.h"
#include <algorithm>
#include <cstring>

namespace neuaura {

static i2s_chan_handle_t rx_handle = nullptr;

bool DualMemsAudio::init(MicMode mode) {
    mode_ = mode;
    i2s_chan_config_t chan_cfg = I2S_CHANNEL_DEFAULT_CONFIG(I2S_NUM_0, I2S_ROLE_MASTER);
    if (i2s_new_channel(&chan_cfg, nullptr, &rx_handle) != ESP_OK) {
        return false;
    }

    // Digital MEMS microphones (e.g. INMP441 / ICS-43434) typically output 24/32-bit I2S slots
    i2s_std_config_t std_cfg = {
        .clk_cfg = I2S_STD_CLK_DEFAULT_CONFIG(NEUAURA_DEFAULT_SAMPLE_RATE_HZ),
        .slot_cfg = I2S_STD_MSB_SLOT_DEFAULT_CONFIG(
            I2S_DATA_BIT_WIDTH_32BIT,
            mode == MicMode::DUAL_STEREO ? I2S_SLOT_MODE_STEREO : I2S_SLOT_MODE_MONO
        ),
        .gpio_cfg = {
            .mclk = I2S_GPIO_UNUSED,
            .bclk = static_cast<gpio_num_t>(NEUAURA_PIN_I2S_BCLK),
            .ws = static_cast<gpio_num_t>(NEUAURA_PIN_I2S_WS),
            .dout = I2S_GPIO_UNUSED,
            .din = static_cast<gpio_num_t>(NEUAURA_PIN_I2S_DIN),
            .invert_flags = { .mclk_inv = false, .bclk_inv = false, .ws_inv = false },
        },
    };

    if (i2s_channel_init_std_mode(rx_handle, &std_cfg) != ESP_OK) {
        return false;
    }
    if (i2s_channel_enable(rx_handle) != ESP_OK) {
        return false;
    }
    initialized_ = true;
    return true;
}

bool DualMemsAudio::selfTestSingleMic() {
    if (!initialized_) return false;
    AudioFrame probe{};
    return readNormalizedFrame(probe, 0);
}

bool DualMemsAudio::readNormalizedFrame(AudioFrame& out_frame, uint32_t seq) {
    if (!initialized_) return false;
    const size_t channels = (mode_ == MicMode::DUAL_STEREO) ? 2 : 1;
    int32_t raw_buf[NEUAURA_I2S_FRAME_SAMPLES * 2] = {};
    size_t bytes_read = 0;
    const size_t target_bytes = NEUAURA_I2S_FRAME_SAMPLES * channels * sizeof(int32_t);

    if (i2s_channel_read(rx_handle, raw_buf, target_bytes, &bytes_read, 100) != ESP_OK) {
        return false;
    }
    const size_t samples_read = bytes_read / (channels * sizeof(int32_t));
    out_frame.sequence_num = seq;
    out_frame.timestamp_us = esp_timer_get_time();
    out_frame.sample_count = static_cast<uint16_t>(std::min<size_t>(samples_read, NEUAURA_I2S_FRAME_SAMPLES));

    // Convert 32-bit I2S MEMS samples -> 16-bit signed normalized mono PCM
    for (size_t i = 0; i < out_frame.sample_count; ++i) {
        if (channels == 2) {
            int32_t left = raw_buf[i * 2] >> 16;
            int32_t right = raw_buf[i * 2 + 1] >> 16;
            out_frame.pcm[i] = static_cast<int16_t>((left + right) / 2);
        } else {
            out_frame.pcm[i] = static_cast<int16_t>(raw_buf[i] >> 16);
        }
    }
    return true;
}

void DualMemsAudio::deinit() {
    if (rx_handle) {
        i2s_channel_disable(rx_handle);
        i2s_del_channel(rx_handle);
        rx_handle = nullptr;
    }
    initialized_ = false;
}

} // namespace neuaura
