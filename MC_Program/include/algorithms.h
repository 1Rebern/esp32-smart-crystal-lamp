#pragma once
#include <Arduino.h>
#include <FastLED.h>
#include <math.h>

namespace LightAlgorithms {

    // Гама-корекція
    inline uint8_t applyGamma(uint8_t value, float gamma = 2.2f) {
        if (value == 0) return 0;
        float normalized = value / 255.0f;
        float corrected = powf(normalized, gamma);
        return (uint8_t)roundf(corrected * 255.0f);
    }

    inline CRGB applyGammaRGB(CRGB color, float gamma = 2.2f) {
        return CRGB(
            applyGamma(color.r, gamma),
            applyGamma(color.g, gamma),
            applyGamma(color.b, gamma)
        );
    }

    // Переведення колірної температури у RGB
    inline CRGB kelvinToRGB(uint16_t kelvin) {
        kelvin = constrain(kelvin, 1500, 6500);
        float temp = kelvin / 100.0f;
        float r, g, b;

        // Червоний канал
        if (temp <= 66.0f) {
            r = 255.0f;
        } else {
            r = temp - 60.0f;
            r = 329.698727446f * powf(r, -0.1332047592f);
            r = constrain(r, 0.0f, 255.0f);
        }

        // Зелений канал
        if (temp <= 66.0f) {
            g = temp;
            g = 99.4708025861f * logf(g) - 161.1195681661f;
            g = constrain(g, 0.0f, 255.0f);
        } else {
            g = temp - 60.0f;
            g = 288.1221695283f * powf(g, -0.0755148492f);
            g = constrain(g, 0.0f, 255.0f);
        }

        // Синій канал
        if (temp >= 66.0f) {
            b = 255.0f;
        } else if (temp <= 19.0f) {
            b = 0.0f;
        } else {
            b = temp - 10.0f;
            b = 138.5177312231f * logf(b) - 305.0447927307f;
            b = constrain(b, 0.0f, 255.0f);
        }

        return CRGB((uint8_t)r, (uint8_t)g, (uint8_t)b);
    }

    // Експоненційна крива імітації світанку
    inline float computeSunriseCurve(float progress, float steepness = 4.2f) {
        progress = constrain(progress, 0.0f, 1.0f);
        return (expf(steepness * progress) - 1.0f) / (expf(steepness) - 1.0f);
    }

    // Експоненційне ковзне середнє (EMA) для усунення впливу випадкових тіней на датчик
    inline float filterLuxEMA(float currentFiltered, float newMeasurement, float alpha = 0.15f) {
        if (currentFiltered < 0.0f) return newMeasurement;
        return alpha * newMeasurement + (1.0f - alpha) * currentFiltered;
    }
}