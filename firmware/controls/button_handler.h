#pragma once

namespace neuaura {

enum class ButtonEvent {
    NONE,
    SHORT_PRESS,
    LONG_PRESS
};

class ButtonHandler {
public:
    void init();
    ButtonEvent poll();
private:
    bool last_level_ = true;
    int64_t pressed_at_us_ = 0;
    bool long_fired_ = false;
};

} // namespace neuaura
