#pragma once
#include <Arduino.h>

// Налаштування Wi-Fi
#define DEFAULT_WIFI_SSID "your_wifi_name"
#define DEFAULT_WIFI_PASS "your_wifi_name"

// Правило часового поясу для України (автоматичний перехід літо/зима)
#define DEFAULT_POSIX_TZ "EET-2EEST,M3.5.0/3,M10.5.0/4"

// Координати для API Open-Meteo(За замовчуванням Київ)
#define DEFAULT_LATITUDE 50.27f
#define DEFAULT_LONGITUDE 30.3125f

// Розпіновка
#define PIN_LED_DATA 16
#define PIN_I2C_SDA 21
#define PIN_I2C_SCL 22
#define PIN_TOUCH_BTN 34

// Параметри верхнього кільця
#define NUM_LEDS 24
#define LED_TYPE WS2812B
#define COLOR_ORDER GRB
#define MAX_POWER_MA 1200 // Апаратний ліміт струму 1.2 А (6 Вт при 5 В)

// Мережеві порти протоколу керування
#define UDP_DISCOVERY_PORT 4210
#define TCP_CONTROL_PORT 4211