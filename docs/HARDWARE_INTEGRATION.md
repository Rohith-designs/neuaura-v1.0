# NEUAURA One Hardware Integration Guide

## Target Physical Specification

- Form factor: Chest-mounted badge (~60 mm H × 40 mm W × 16 mm D, matte graphite `#16191D`)
- MCU: ESP32-S3 with PSRAM & Wi-Fi / BLE
- Microphones: Dual front-facing digital I2S MEMS microphones (e.g., INMP441 / ICS-43434 class)
- Controls & Feedback: 1 debounced multifunction button, horizontal RGB LED, PWM vibration motor, USB-C charging

## Configurable Pinout (`firmware/configuration/neuaura_pins.h`)

All pins are guarded by `#ifndef` macros so they can be overridden per PCB revision via ESP-IDF `sdkconfig` or CMake compiler definitions:
- `NEUAURA_PIN_I2S_BCLK` (default `4`), `NEUAURA_PIN_I2S_WS` (default `5`), `NEUAURA_PIN_I2S_DIN` (default `6`)
- `NEUAURA_PIN_BUTTON` (default `0`)
- `NEUAURA_PIN_LED_R` (`10`), `NEUAURA_PIN_LED_G` (`11`), `NEUAURA_PIN_LED_B` (`12`)
- `NEUAURA_PIN_VIBRATION` (`13`)
- `NEUAURA_BATTERY_ADC_GPIO` (`-1` disabled by default until ADC divider is fitted)

## Build & Flash (Requires ESP-IDF v5.x Toolchain)

```bash
cd firmware
idf.py set-target esp32s3
idf.py build
idf.py -p COM3 flash monitor
```

> Note: Physical ESP32-S3 compilation and flashing were not executed in this workspace because ESP-IDF and physical hardware are external to the local workstation. Use the Virtual Wearable Simulator at `/simulator` to test the exact same WebSocket & device protocol.
