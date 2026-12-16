#pragma once

/**
 * NEUAURA One (ESP32-S3) Hardware Configuration Header
 * All GPIO pins are configurable via Kconfig / build flags and MUST be verified
 * against the target PCB schematic before flashing production hardware.
 */

#define NEUAURA_FW_VERSION "1.0.0-fw"
#define NEUAURA_DEFAULT_SAMPLE_RATE_HZ 16000
#define NEUAURA_I2S_FRAME_SAMPLES 320        // 20 ms @ 16 kHz
#define NEUAURA_AUDIO_RING_FRAMES 64         // Bounded ~1.28s PSRAM/RAM ring buffer

// I2S Dual MEMS Microphones (override via -D flags or sdkconfig)
#ifndef NEUAURA_PIN_I2S_BCLK
#define NEUAURA_PIN_I2S_BCLK 4
#endif
#ifndef NEUAURA_PIN_I2S_WS
#define NEUAURA_PIN_I2S_WS 5
#endif
#ifndef NEUAURA_PIN_I2S_DIN
#define NEUAURA_PIN_I2S_DIN 6
#endif

// Multifunction Push Button (active low with internal pull-up)
#ifndef NEUAURA_PIN_BUTTON
#define NEUAURA_PIN_BUTTON 0
#endif

// RGB Status LED Channels (PWM / LEDC)
#ifndef NEUAURA_PIN_LED_R
#define NEUAURA_PIN_LED_R 10
#endif
#ifndef NEUAURA_PIN_LED_G
#define NEUAURA_PIN_LED_G 11
#endif
#ifndef NEUAURA_PIN_LED_B
#define NEUAURA_PIN_LED_B 12
#endif

// Haptic Vibration Motor Driver Pin
#ifndef NEUAURA_PIN_VIBRATION
#define NEUAURA_PIN_VIBRATION 13
#endif

// Optional Battery Voltage ADC Channel (set -1 if unsupported on devkit)
#ifndef NEUAURA_BATTERY_ADC_GPIO
#define NEUAURA_BATTERY_ADC_GPIO -1
#endif
