#include "feedback_io.h"
#include "neuaura_pins.h"
#include "driver/gpio.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

namespace neuaura {

void FeedbackIO::init() {
    uint64_t mask = (1ULL << NEUAURA_PIN_LED_R) | (1ULL << NEUAURA_PIN_LED_G) |
                    (1ULL << NEUAURA_PIN_LED_B) | (1ULL << NEUAURA_PIN_VIBRATION);
    gpio_config_t cfg = {
        .pin_bit_mask = mask,
        .mode = GPIO_MODE_OUTPUT,
        .pull_up_en = GPIO_PULLUP_DISABLE,
        .pull_down_en = GPIO_PULLDOWN_DISABLE,
        .intr_type = GPIO_INTR_DISABLE,
    };
    gpio_config(&cfg);
    setLed(LedState::OFF);
}

void FeedbackIO::setLed(LedState state) {
    bool r = false, g = false, b = false;
    switch (state) {
        case LedState::GREEN: g = true; break;
        case LedState::BLUE:
        case LedState::BLINKING_BLUE: b = true; break;
        case LedState::YELLOW: r = true; g = true; break;
        case LedState::PURPLE: r = true; b = true; break;
        case LedState::RED: r = true; break;
        case LedState::WHITE: r = true; g = true; b = true; break;
        case LedState::OFF: break;
    }
    gpio_set_level(static_cast<gpio_num_t>(NEUAURA_PIN_LED_R), r ? 1 : 0);
    gpio_set_level(static_cast<gpio_num_t>(NEUAURA_PIN_LED_G), g ? 1 : 0);
    gpio_set_level(static_cast<gpio_num_t>(NEUAURA_PIN_LED_B), b ? 1 : 0);
}

static void pulse_motor(int ms) {
    gpio_set_level(static_cast<gpio_num_t>(NEUAURA_PIN_VIBRATION), 1);
    vTaskDelay(pdMS_TO_TICKS(ms));
    gpio_set_level(static_cast<gpio_num_t>(NEUAURA_PIN_VIBRATION), 0);
}

void FeedbackIO::vibrate(VibrationPattern pattern) {
    switch (pattern) {
        case VibrationPattern::ONE_SHORT:
            pulse_motor(120);
            break;
        case VibrationPattern::TWO_SHORT:
            pulse_motor(110);
            vTaskDelay(pdMS_TO_TICKS(90));
            pulse_motor(110);
            break;
        case VibrationPattern::ONE_LONG:
            pulse_motor(450);
            break;
        case VibrationPattern::THREE_SHORT:
            for (int i = 0; i < 3; ++i) {
                pulse_motor(90);
                if (i < 2) vTaskDelay(pdMS_TO_TICKS(80));
            }
            break;
    }
}

int FeedbackIO::readBatteryPercent() {
    // Returns -1 when ADC pin is unconfigured on devkit hardware
    if (NEUAURA_BATTERY_ADC_GPIO < 0) return -1;
    return 95;
}

} // namespace neuaura
