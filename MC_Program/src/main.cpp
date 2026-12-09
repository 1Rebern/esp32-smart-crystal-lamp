#include <Arduino.h>
#include <Wire.h>
#include <WiFi.h>
#include <WiFiUdp.h>
#include <HTTPClient.h>
#include <time.h>
#include <BH1750.h>
#include <FastLED.h>
#include <Preferences.h>
#include <ArduinoJson.h>

#include "config.h"
#include "algorithms.h"

// Стани і режими
enum LampMode {
    MODE_OFF = 0,
    MODE_MANUAL = 1,
    MODE_ADAPTIVE = 2
};

enum FsmState {
    STATE_OFF,
    STATE_MANUAL_DECOR,
    STATE_DAY_AMBIENT,
    STATE_EVENING_CIRCADIAN,
    STATE_NIGHT,
    STATE_SUNRISE
};

// Глобальні
CRGB leds[NUM_LEDS];
BH1750 lightMeter(0x23);
Preferences prefs;

WiFiUDP udpDiscovery;
WiFiServer tcpServer(TCP_CONTROL_PORT);
WiFiClient activeClient;

// Базові налаштування
struct LampConfig {
    uint8_t mode = MODE_ADAPTIVE;
    String effect = "gradient";     // solid, gradient, rainbow, aurora, candle
    uint8_t hue1 = 190;
    uint8_t hue2 = 250;
    uint8_t brightness = 180;
    uint8_t speed = 40;
    uint8_t wakeH = 7;
    uint8_t wakeM = 0;
    uint8_t sunriseDur = 30;        // хв
    uint8_t sleepH = 23;
    uint8_t sleepM = 30;
    bool weatherCorr = true;
    bool nightLight = false;        // Нічник
    bool sunriseAnyMode = true;     // Запуск світанку в будь-якому режимі
    String posixTz = DEFAULT_POSIX_TZ;
    float lat = DEFAULT_LATITUDE;
    float lon = DEFAULT_LONGITUDE;
} cfg;

// Телиметрія і стан
FsmState currentState = STATE_DAY_AMBIENT;
bool bh1750Available = false;
float rawLux = 50.0f;
float filteredLux = -1.0f;
int cloudinessPct = 50;

uint8_t currentBrightnessPct = 0;
uint16_t currentCctKelvin = 4000;

bool demoSunriseActive = false;
bool sunriseDismissed = false;
unsigned long demoSunriseStartMs = 0;
const unsigned long DEMO_SUNRISE_DURATION_MS = 30000;

bool netServicesStarted = false;
unsigned long lastSensorMs = 0;
unsigned long lastRenderMs = 0;
unsigned long lastWeatherMs = 0;
unsigned long lastWiFiCheckMs = 0;

bool lastBtnState = false;
unsigned long btnPressStartMs = 0;
bool longPressHandled = false;

String stateToString(FsmState st) {
    switch (st) {
        case STATE_OFF:               return "OFF";
        case STATE_MANUAL_DECOR:      return "MANUAL_DECOR";
        case STATE_DAY_AMBIENT:       return "DAY_AMBIENT";
        case STATE_EVENING_CIRCADIAN: return "EVENING_CIRCADIAN";
        case STATE_NIGHT:             return "NIGHT";
        case STATE_SUNRISE:           return "SUNRISE";
        default:                      return "UNKNOWN";
    }
}

String modeToString(uint8_t m) {
    if (m == MODE_OFF) return "off";
    if (m == MODE_MANUAL) return "manual";
    return "adaptive";
}

bool getCurrentTimeStruct(struct tm &timeinfo) {
    if (!getLocalTime(&timeinfo, 2)) {
        return false;
    }
    return (timeinfo.tm_year >= 120);
}

String getFormattedTimeStr() {
    struct tm timeinfo;
    if (!getCurrentTimeStruct(timeinfo)) {
        return "00:00:00";
    }
    char buf[16];
    strftime(buf, sizeof(buf), "%H:%M:%S", &timeinfo);
    return String(buf);
}

void saveConfigToNVS() {
    prefs.begin("crystal_lamp", false);
    prefs.putUChar("mode", cfg.mode);
    prefs.putString("effect", cfg.effect);
    prefs.putUChar("h1", cfg.hue1);
    prefs.putUChar("h2", cfg.hue2);
    prefs.putUChar("bri", cfg.brightness);
    prefs.putUChar("spd", cfg.speed);
    prefs.putUChar("wakeH", cfg.wakeH);
    prefs.putUChar("wakeM", cfg.wakeM);
    prefs.putUChar("sunDur", cfg.sunriseDur);
    prefs.putUChar("sleepH", cfg.sleepH);
    prefs.putUChar("sleepM", cfg.sleepM);
    prefs.putBool("wCorr", cfg.weatherCorr);
    prefs.putBool("nLight", cfg.nightLight);
    prefs.putBool("sunAny", cfg.sunriseAnyMode);
    prefs.putString("tz", cfg.posixTz);
    prefs.putFloat("lat", cfg.lat);
    prefs.putFloat("lon", cfg.lon);
    prefs.end();
}

void loadConfigFromNVS() {
    prefs.begin("crystal_lamp", true);
    cfg.mode = prefs.getUChar("mode", MODE_ADAPTIVE);
    cfg.effect = prefs.getString("effect", "gradient");
    cfg.hue1 = prefs.getUChar("h1", 190);
    cfg.hue2 = prefs.getUChar("h2", 250);
    cfg.brightness = prefs.getUChar("bri", 180);
    cfg.speed = prefs.getUChar("spd", 40);
    cfg.wakeH = prefs.getUChar("wakeH", 7);
    cfg.wakeM = prefs.getUChar("wakeM", 0);
    cfg.sunriseDur = prefs.getUChar("sunDur", 30);
    cfg.sleepH = prefs.getUChar("sleepH", 23);
    cfg.sleepM = prefs.getUChar("sleepM", 30);
    cfg.weatherCorr = prefs.getBool("wCorr", true);
    cfg.nightLight = prefs.getBool("nLight", false);
    cfg.sunriseAnyMode = prefs.getBool("sunAny", true);
    cfg.posixTz = prefs.getString("tz", DEFAULT_POSIX_TZ);
    cfg.lat = prefs.getFloat("lat", DEFAULT_LATITUDE);
    cfg.lon = prefs.getFloat("lon", DEFAULT_LONGITUDE);
    prefs.end();
}

// Робота із API Open-Meteo
void updateWeatherCloudiness() {
    if (WiFi.status() != WL_CONNECTED) return;

    HTTPClient http;
    http.setTimeout(1500);
    String url = "http://api.open-meteo.com/v1/forecast?latitude=" + String(cfg.lat, 4) +
                 "&longitude=" + String(cfg.lon, 4) + "&current=cloud_cover";

    if (http.begin(url)) {
        int httpCode = http.GET();
        if (httpCode == HTTP_CODE_OK) {
            String payload = http.getString();
            JsonDocument doc;
            if (!deserializeJson(doc, payload)) {
                if (doc["current"]["cloud_cover"].is<int>()) {
                    cloudinessPct = doc["current"]["cloud_cover"].as<int>();
                    Serial.printf("[Weather] Cloud cover updated: %d%%\n", cloudinessPct);
                }
            }
        }
        http.end();
    }
}

// Сенсорна кнопка
void handleTouchButton() {
    bool pressed = (digitalRead(PIN_TOUCH_BTN) == HIGH);
    unsigned long now = millis();

    if (pressed && !lastBtnState) {
        btnPressStartMs = now;
        longPressHandled = false;
    } else if (pressed && lastBtnState) {
        if (!longPressHandled && (now - btnPressStartMs > 800)) {
            longPressHandled = true;
            demoSunriseActive = false;
            if (currentState == STATE_SUNRISE) sunriseDismissed = true;
            cfg.mode = MODE_MANUAL;
            if (cfg.effect == "gradient") cfg.effect = "rainbow";
            else if (cfg.effect == "rainbow") cfg.effect = "aurora";
            else if (cfg.effect == "aurora") cfg.effect = "candle";
            else if (cfg.effect == "candle") cfg.effect = "solid";
            else cfg.effect = "gradient";
            saveConfigToNVS();
            Serial.println("[Touch] Long press -> Effect: " + cfg.effect);
        }
    } else if (!pressed && lastBtnState) {
        unsigned long pressDur = now - btnPressStartMs;
        if (!longPressHandled && pressDur > 35) {
            if (currentState == STATE_SUNRISE) {
                demoSunriseActive = false;
                sunriseDismissed = true;
                Serial.println("[Touch] Sunrise dismissed.");
            } else {
                cfg.mode = (cfg.mode + 1) % 3;
                saveConfigToNVS();
                Serial.println("[Touch] Short tap -> Mode: " + modeToString(cfg.mode));
            }
        }
    }
    lastBtnState = pressed;
}

void evaluateFSM() {
    if (demoSunriseActive) {
        currentState = STATE_SUNRISE;
        return;
    }

    struct tm timeinfo;
    bool hasTime = getCurrentTimeStruct(timeinfo);
    int curMinutes = hasTime ? (timeinfo.tm_hour * 60 + timeinfo.tm_min) : 720;

    int wakeMinutes = cfg.wakeH * 60 + cfg.wakeM;
    int sunriseStartMinutes = (wakeMinutes - cfg.sunriseDur + 1440) % 1440;
    int sunriseWindowLen = cfg.sunriseDur + 10; // Тривалість світанку + 10 хв утримання піку

    bool inSunriseWindow = false;
    if (hasTime) {
        int minsSinceStart = (curMinutes - sunriseStartMinutes + 1440) % 1440;
        inSunriseWindow = (minsSinceStart >= 0 && minsSinceStart <= sunriseWindowLen);
    }

    if (!inSunriseWindow) {
        sunriseDismissed = false;
    } else if (!sunriseDismissed) {
        bool canTriggerSunrise = (cfg.mode == MODE_ADAPTIVE) || cfg.sunriseAnyMode;
        if (canTriggerSunrise) {
            currentState = STATE_SUNRISE;
            return;
        }
    }

    if (cfg.mode == MODE_OFF) {
        currentState = STATE_OFF;
        return;
    }

    if (cfg.mode == MODE_MANUAL) {
        currentState = STATE_MANUAL_DECOR;
        return;
    }

    if (!hasTime) {
        currentState = STATE_DAY_AMBIENT;
        return;
    }

    int sleepMinutes = cfg.sleepH * 60 + cfg.sleepM;
    int eveningStartMinutes = (sleepMinutes - 90 + 1440) % 1440;
    int minsSinceEvening = (curMinutes - eveningStartMinutes + 1440) % 1440;

    if (minsSinceEvening >= 0 && minsSinceEvening < 90) {
        currentState = STATE_EVENING_CIRCADIAN;
        return;
    }

    int nightDuration = (sunriseStartMinutes - sleepMinutes + 1440) % 1440;
    int minsSinceSleep = (curMinutes - sleepMinutes + 1440) % 1440;

    if (minsSinceSleep >= 0 && minsSinceSleep < nightDuration) {
        currentState = STATE_NIGHT;
    } else {
        currentState = STATE_DAY_AMBIENT;
    }
}

// Рендеринг світлодіодного кільця
void renderLighting() {
    if (currentState == STATE_OFF) {
        fadeToBlackBy(leds, NUM_LEDS, 25);
        currentBrightnessPct = 0;
        FastLED.show();
        return;
    }

    if (currentState == STATE_MANUAL_DECOR) {
        uint8_t gBri = LightAlgorithms::applyGamma(cfg.brightness);
        currentBrightnessPct = map(cfg.brightness, 0, 255, 0, 100);
        currentCctKelvin = 0;

        if (cfg.effect == "solid") {
            CRGB c = CHSV(cfg.hue1, 255, gBri);
            fill_solid(leds, NUM_LEDS, c);
        } 
        else if (cfg.effect == "gradient") {
            for (int i = 0; i < NUM_LEDS; i++) {
                uint8_t dist = (i <= NUM_LEDS / 2) ? i : (NUM_LEDS - i);
                uint8_t blendRatio = map(dist, 0, NUM_LEDS / 2, 0, 255);
                uint8_t hue = lerp8by8(cfg.hue1, cfg.hue2, blendRatio);
                leds[i] = CHSV(hue, 245, gBri);
            }
        } 
        else if (cfg.effect == "rainbow") {
            uint8_t baseHue = (millis() / max(5, (105 - cfg.speed))) & 0xFF;
            fill_rainbow(leds, NUM_LEDS, baseHue, 256 / NUM_LEDS);
            FastLED.setBrightness(gBri);
            FastLED.show();
            FastLED.setBrightness(255);
            return;
        } 
        else if (cfg.effect == "aurora") {
            uint16_t t = millis() / max(8, (110 - cfg.speed));
            for (int i = 0; i < NUM_LEDS; i++) {
                uint8_t wave = sin8(t + i * 16);
                uint8_t hue = lerp8by8(cfg.hue1, cfg.hue2, wave);
                leds[i] = CHSV(hue, 230, scale8(gBri, map(wave, 0, 255, 110, 255)));
            }
        } 
        else if (cfg.effect == "candle") {
            for (int i = 0; i < NUM_LEDS; i++) {
                uint8_t flicker = random8(170, 255);
                uint8_t bri = scale8(gBri, flicker);
                leds[i] = CHSV(22 + random8(0, 10), 240, bri);
            }
        }
        FastLED.show();
        return;
    }

    struct tm timeinfo;
    getCurrentTimeStruct(timeinfo);

    if (currentState == STATE_SUNRISE) {
        float progress = 0.0f;
        if (demoSunriseActive) {
            progress = (float)(millis() - demoSunriseStartMs) / (float)DEMO_SUNRISE_DURATION_MS;
            if (progress >= 1.0f) {
                progress = 1.0f;
                if (millis() - demoSunriseStartMs > DEMO_SUNRISE_DURATION_MS + 3000) {
                    demoSunriseActive = false;
                }
            }
        } else {
            int curSec = timeinfo.tm_hour * 3600 + timeinfo.tm_min * 60 + timeinfo.tm_sec;
            int wakeSec = cfg.wakeH * 3600 + cfg.wakeM * 60;
            int durSec = cfg.sunriseDur * 60;
            int startSec = (wakeSec - durSec + 86400) % 86400;
            int elapsedSec = (curSec - startSec + 86400) % 86400;
            progress = constrain((float)elapsedSec / (float)durSec, 0.0f, 1.0f);
        }

        float curve = LightAlgorithms::computeSunriseCurve(progress, 4.2f);
        float weatherBoost = cfg.weatherCorr ? (0.75f + 0.25f * (cloudinessPct / 100.0f)) : 0.85f;
        float targetBri = constrain(curve * weatherBoost, 0.02f, 1.0f);

        currentBrightnessPct = (uint8_t)roundf(targetBri * 100.0f);
        currentCctKelvin = (uint16_t)(1800 + progress * (5500 - 1800));

        CRGB baseColor = LightAlgorithms::kelvinToRGB(currentCctKelvin);
        baseColor.nscale8_video((uint8_t)(targetBri * 255.0f));
        fill_solid(leds, NUM_LEDS, baseColor);
        FastLED.show();
        return;
    }

    if (currentState == STATE_EVENING_CIRCADIAN) {
        int curMin = timeinfo.tm_hour * 60 + timeinfo.tm_min;
        int sleepMin = cfg.sleepH * 60 + cfg.sleepM;
        int diff = (sleepMin - curMin + 1440) % 1440;
        float eveningProgress = 1.0f - constrain((float)diff / 90.0f, 0.0f, 1.0f);

        currentCctKelvin = (uint16_t)(4000 - eveningProgress * 2000);
        float luxFactor = constrain(filteredLux / 150.0f, 0.12f, 0.65f);
        float finalBri = luxFactor * (1.0f - 0.5f * eveningProgress);
        currentBrightnessPct = (uint8_t)roundf(finalBri * 100.0f);

        CRGB c = LightAlgorithms::kelvinToRGB(currentCctKelvin);
        c.nscale8_video((uint8_t)(finalBri * 255.0f));
        fill_solid(leds, NUM_LEDS, c);
        FastLED.show();
        return;
    }

    if (currentState == STATE_NIGHT) {
        currentCctKelvin = 1900;
        if (cfg.nightLight && filteredLux < 15.0f) {
            currentBrightnessPct = 5;
            CRGB c = LightAlgorithms::kelvinToRGB(1900);
            c.nscale8_video(14);
            fill_solid(leds, NUM_LEDS, c);
        } else {
            currentBrightnessPct = 0;
            fill_solid(leds, NUM_LEDS, CRGB::Black);
        }
        FastLED.show();
        return;
    }

    if (currentState == STATE_DAY_AMBIENT) {
        currentCctKelvin = (cloudinessPct > 60) ? 5500 : 4500;
        float targetBri = 0.0f;
        if (filteredLux < 300.0f) {
            targetBri = map((long)constrain(filteredLux, 10.0f, 300.0f), 10, 300, 75, 15) / 100.0f;
        } else {
            targetBri = 0.10f;
        }
        currentBrightnessPct = (uint8_t)roundf(targetBri * 100.0f);
        CRGB c = LightAlgorithms::kelvinToRGB(currentCctKelvin);
        c.nscale8_video((uint8_t)(targetBri * 255.0f));
        fill_solid(leds, NUM_LEDS, c);
        FastLED.show();
    }
}

// Ззв'язок через Json
void sendTelemetry(WiFiClient &client) {
    struct tm timeinfo;
    bool isDst = false;
    if (getCurrentTimeStruct(timeinfo)) {
        isDst = (timeinfo.tm_isdst > 0);
    }

    JsonDocument resp;
    resp["status"] = "ok";
    resp["device"] = "SmartCrystalLamp";
    resp["mode"] = modeToString(cfg.mode);
    resp["state"] = stateToString(currentState);
    resp["lux"] = roundf(filteredLux * 10.0f) / 10.0f;
    resp["raw_lux"] = roundf(rawLux * 10.0f) / 10.0f;
    resp["sensor_ok"] = bh1750Available;
    resp["cloudiness"] = cloudinessPct;
    resp["brightness_pct"] = currentBrightnessPct;
    resp["cct_kelvin"] = currentCctKelvin;
    resp["time"] = getFormattedTimeStr();
    resp["dst_active"] = isDst;

    JsonObject settings = resp["settings"].to<JsonObject>();
    settings["effect"] = cfg.effect;
    settings["h1"] = cfg.hue1;
    settings["h2"] = cfg.hue2;
    settings["brightness"] = cfg.brightness;
    settings["speed"] = cfg.speed;
    settings["wake_h"] = cfg.wakeH;
    settings["wake_m"] = cfg.wakeM;
    settings["sunrise_dur"] = cfg.sunriseDur;
    settings["sleep_h"] = cfg.sleepH;
    settings["sleep_m"] = cfg.sleepM;
    settings["weather_corr"] = cfg.weatherCorr;
    settings["night_light"] = cfg.nightLight;
    settings["sunrise_any_mode"] = cfg.sunriseAnyMode;

    String out;
    serializeJson(resp, out);
    client.println(out);
}

void processTcpCommand(const String &line, WiFiClient &client) {
    JsonDocument doc;
    DeserializationError err = deserializeJson(doc, line);
    if (err) {
        client.println("{\"status\":\"error\",\"msg\":\"invalid_json\"}");
        return;
    }

    String cmd = doc["cmd"] | "";

    if (cmd == "set_mode") {
        String m = doc["mode"] | "adaptive";
        demoSunriseActive = false;
        if (currentState == STATE_SUNRISE) {
            sunriseDismissed = true;
        }
        if (m == "off") cfg.mode = MODE_OFF;
        else if (m == "manual") cfg.mode = MODE_MANUAL;
        else cfg.mode = MODE_ADAPTIVE;
        saveConfigToNVS();
    } 
    else if (cmd == "set_decor") {
        cfg.mode = MODE_MANUAL;
        demoSunriseActive = false;
        if (currentState == STATE_SUNRISE) {
            sunriseDismissed = true;
        }
        if (doc["effect"].is<const char*>()) cfg.effect = doc["effect"].as<String>();
        if (doc["h1"].is<int>()) cfg.hue1 = constrain(doc["h1"].as<int>(), 0, 255);
        if (doc["h2"].is<int>()) cfg.hue2 = constrain(doc["h2"].as<int>(), 0, 255);
        if (doc["brightness"].is<int>()) cfg.brightness = constrain(doc["brightness"].as<int>(), 0, 255);
        if (doc["speed"].is<int>()) cfg.speed = constrain(doc["speed"].as<int>(), 1, 100);
        bool shouldSave = doc["save"] | true;
        if (shouldSave) {
            saveConfigToNVS();
        }
    }
    else if (cmd == "set_schedule") {
        if (doc["wake_h"].is<int>()) cfg.wakeH = constrain(doc["wake_h"].as<int>(), 0, 23);
        if (doc["wake_m"].is<int>()) cfg.wakeM = constrain(doc["wake_m"].as<int>(), 0, 59);
        if (doc["sunrise_dur"].is<int>()) cfg.sunriseDur = constrain(doc["sunrise_dur"].as<int>(), 5, 60);
        if (doc["sleep_h"].is<int>()) cfg.sleepH = constrain(doc["sleep_h"].as<int>(), 0, 23);
        if (doc["sleep_m"].is<int>()) cfg.sleepM = constrain(doc["sleep_m"].as<int>(), 0, 59);
        if (doc["weather_corr"].is<bool>()) cfg.weatherCorr = doc["weather_corr"].as<bool>();
        if (doc["night_light"].is<bool>()) cfg.nightLight = doc["night_light"].as<bool>();
        if (doc["sunrise_any_mode"].is<bool>()) cfg.sunriseAnyMode = doc["sunrise_any_mode"].as<bool>();
        sunriseDismissed = false;
        saveConfigToNVS();
    } 
    else if (cmd == "set_location") {
        if (doc["lat"].is<float>()) cfg.lat = doc["lat"].as<float>();
        if (doc["lon"].is<float>()) cfg.lon = doc["lon"].as<float>();
        if (doc["posix_tz"].is<const char*>()) {
            cfg.posixTz = doc["posix_tz"].as<String>();
            configTzTime(cfg.posixTz.c_str(), "pool.ntp.org", "time.nist.gov");
        }
        saveConfigToNVS();
        updateWeatherCloudiness();
    } 
    else if (cmd == "test_sunrise") {
        demoSunriseActive = true;
        demoSunriseStartMs = millis();
    }

    evaluateFSM();
    sendTelemetry(client);
}

void handleNetworking() {
    int packetSize = udpDiscovery.parsePacket();
    if (packetSize > 0) {
        char buf[128];
        int len = udpDiscovery.read(buf, sizeof(buf) - 1);
        if (len > 0) {
            buf[len] = '\0';
            if (strstr(buf, "DISCOVER") != nullptr) {
                JsonDocument resp;
                resp["device"] = "SmartCrystalLamp";
                resp["ip"] = WiFi.localIP().toString();
                resp["port"] = TCP_CONTROL_PORT;
                resp["fw"] = "1.1";
                String reply;
                serializeJson(resp, reply);

                udpDiscovery.beginPacket(udpDiscovery.remoteIP(), udpDiscovery.remotePort());
                udpDiscovery.print(reply);
                udpDiscovery.endPacket();
            }
        }
    }

    if (!activeClient || !activeClient.connected()) {
        WiFiClient newClient = tcpServer.available();
        if (newClient) {
            activeClient = newClient;
            activeClient.setNoDelay(true);
        }
    }

    if (activeClient && activeClient.connected() && activeClient.available()) {
        String line = activeClient.readStringUntil('\n');
        line.trim();
        if (line.length() > 0) {
            processTcpCommand(line, activeClient);
        }
    }

    WiFiClient newClient = tcpServer.available();
    if (newClient) {
        if (activeClient) {
            activeClient.stop();
        }
        activeClient = newClient;
        activeClient.setNoDelay(true);
    }
}

void setup() {
    Serial.begin(115200);
    delay(200);
    Serial.println("\n--- Smart Crystal Lamp Booting ---");

    pinMode(PIN_TOUCH_BTN, INPUT);
    loadConfigFromNVS();

    FastLED.addLeds<LED_TYPE, PIN_LED_DATA, COLOR_ORDER>(leds, NUM_LEDS).setCorrection(TypicalLEDStrip);
    FastLED.setMaxPowerInVoltsAndMilliamps(5, MAX_POWER_MA);
    fill_solid(leds, NUM_LEDS, CRGB::Black);
    FastLED.show();

    Wire.begin(PIN_I2C_SDA, PIN_I2C_SCL);
    if (lightMeter.begin(BH1750::CONTINUOUS_HIGH_RES_MODE)) {
        bh1750Available = true;
        Serial.println("[I2C] BH1750 initialized successfully.");
    } else {
        bh1750Available = false;
        filteredLux = 50.0f;
        Serial.println("[I2C] WARNING: BH1750 not found! Using fallback 50 lux.");
    }

    WiFi.mode(WIFI_STA);
    WiFi.begin(DEFAULT_WIFI_SSID, DEFAULT_WIFI_PASS);
    Serial.print("[WiFi] Connecting");
    unsigned long wifiStart = millis();
    while (WiFi.status() != WL_CONNECTED && millis() - wifiStart < 10000) {
        delay(250);
        Serial.print(".");
    }
    Serial.println();
}

void loop() {
    unsigned long now = millis();

    handleTouchButton();

    if (now - lastSensorMs >= 250) {
        lastSensorMs = now;
        if (bh1750Available && lightMeter.measurementReady()) {
            float lux = lightMeter.readLightLevel();
            if (lux >= 0.0f) {
                rawLux = lux;
                filteredLux = LightAlgorithms::filterLuxEMA(filteredLux, rawLux, 0.15f);
            }
        }
    }

    if (WiFi.status() == WL_CONNECTED) {
        if (!netServicesStarted) {
            Serial.printf("[WiFi] Connected! IP: %s\n", WiFi.localIP().toString().c_str());
            configTzTime(cfg.posixTz.c_str(), "pool.ntp.org", "time.nist.gov");
            updateWeatherCloudiness();
            lastWeatherMs = now;
            udpDiscovery.begin(UDP_DISCOVERY_PORT);
            tcpServer.begin();
            netServicesStarted = true;
        }
        handleNetworking();

        if (now - lastWeatherMs >= 1800000UL) {
            lastWeatherMs = now;
            updateWeatherCloudiness();
        }
    } else if (now - lastWiFiCheckMs >= 15000) {
        lastWiFiCheckMs = now;
        WiFi.reconnect();
    }

    if (now - lastRenderMs >= 20) {
        lastRenderMs = now;
        evaluateFSM();
        renderLighting();
    }
}