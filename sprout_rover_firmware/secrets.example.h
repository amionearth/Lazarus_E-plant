#ifndef SECRETS_H
#define SECRETS_H

// Wi-Fi Station (STA) credentials - connect to your shared local home router or phone hotspot
const char* STA_SSID = "YOUR_WIFI_SSID";
const char* STA_PASS = "YOUR_WIFI_PASSWORD";

// Fallback SoftAP credentials if STA connection fails within 10 seconds
const char* AP_SSID = "ESP32-4WD-Rover";
const char* AP_PASS = "12345678";

#endif
