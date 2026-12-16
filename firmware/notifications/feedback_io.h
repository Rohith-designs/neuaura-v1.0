#pragma once

namespace neuaura {

enum class LedState {
    GREEN,
    BLUE,
    BLINKING_BLUE,
    YELLOW,
    PURPLE,
    RED,
    WHITE,
    OFF
};

enum class VibrationPattern {
    ONE_SHORT,
    TWO_SHORT,
    ONE_LONG,
    THREE_SHORT
};

class FeedbackIO {
public:
    void init();
    void setLed(LedState state);
    void vibrate(VibrationPattern pattern);
    int readBatteryPercent();
};

} // namespace neuaura
