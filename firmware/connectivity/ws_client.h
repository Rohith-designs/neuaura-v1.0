#pragma once
#include <cstdint>
#include <string>
#include "i2s_dual_mems.h"

namespace neuaura {

class WearableWsClient {
public:
    bool connect(const std::string& ws_url, const std::string& device_token);
    bool sendBinaryAudioFrame(const AudioFrame& frame);
    bool sendHeartbeat(int battery_percent, const std::string& state);
    bool isConnected() const;
    void disconnect();
};

} // namespace neuaura
