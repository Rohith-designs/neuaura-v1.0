#pragma once
#include <cstddef>
#include <cstdint>

namespace neuaura {

enum class MicMode {
    SINGLE_LEFT = 1,
    DUAL_STEREO = 2
};

struct AudioFrame {
    uint32_t sequence_num;
    int64_t timestamp_us;
    uint16_t sample_count;
    int16_t pcm[320]; // Normalized 16kHz 16-bit signed mono PCM
};

class DualMemsAudio {
public:
    bool init(MicMode mode = MicMode::DUAL_STEREO);
    bool selfTestSingleMic();
    bool readNormalizedFrame(AudioFrame& out_frame, uint32_t seq);
    void deinit();

private:
    MicMode mode_ = MicMode::DUAL_STEREO;
    bool initialized_ = false;
};

} // namespace neuaura
