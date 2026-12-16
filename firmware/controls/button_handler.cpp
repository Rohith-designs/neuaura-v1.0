#include "button_handler.h"
#include "neuaura_pins.h"
#include "driver/gpio.h"
#include "esp_timer.h"

namespace neuaura {

static constexpr int64_t DEBOUNCE_US = 35000;
static constexpr int64_t LONG_PRESS_US = 800000;

void ButtonHandler::init() {
    gpio_config_t io_conf = {
        .pin_bit_mask = (1ULL << NEUAURA_PIN_BUTTON),
        .mode = GPIO_MODE_INPUT,
        .pull_up_en = GPIO_PULLUP_ENABLE,
        .pull_down_en = GPIO_PULLDOWN_DISABLE,
        .intr_type = GPIO_INTR_DISABLE,
    };
    gpio_config(&io_conf);
}

ButtonEvent ButtonHandler::poll() {
    bool level = gpio_get_level(static_cast<gpio_num_t>(NEUAURA_PIN_BUTTON)) != 0;
    int64_t now = esp_timer_get_time();

    if (!level && last_level_) {
        pressed_at_us_ = now;
        long_fired_ = false;
    } else if (!level && !last_level_) {
        if (!long_fired_ && (now - pressed_at_us_) >= LONG_PRESS_US) {
            long_fired_ = true;
            last_level_ = level;
            return ButtonEvent::LONG_PRESS;
        }
    } else if (level && !last_level_) {
        if (!long_fired_ && (now - pressed_at_us_) >= DEBOUNCE_US) {
            last_level_ = level;
            return ButtonEvent::SHORT_PRESS;
        }
    }
    last_level_ = level;
    return ButtonEvent::NONE;
}

} // namespace neuaura
