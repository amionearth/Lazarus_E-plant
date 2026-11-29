# ESP32 Rover Wiring & Hardware Guide

> [!CAUTION]
> **STRICT COMPLIANCE NOTICE:**
> The PIR motion sensor, servo motor, and physical candy dispenser have been **PERMANENTLY REMOVED** from the SPROUT robotics platform. Do NOT connect any PIR sensor to the ESP32.

---

## 1. NodeMCU ESP32 Pin Assignment Table

| Component | Pin Function | ESP32 GPIO | Notes |
| :--- | :--- | :--- | :--- |
| **L298N Motor Driver** | IN1 (Left Forward) | GPIO 18 | Direction control |
| | IN2 (Left Backward) | GPIO 19 | Direction control |
| | IN3 (Right Forward) | GPIO 21 | Direction control |
| | IN4 (Right Backward) | GPIO 22 | Direction control |
| | ENA (Left Speed PWM) | GPIO 5 | 8-bit PWM (0-255) |
| | ENB (Right Speed PWM)| GPIO 23 | 8-bit PWM (0-255) |
| **HC-SR04 Sonar** | TRIG (Trigger) | GPIO 12 | 10µs pulse output |
| | ECHO (Echo Return) | GPIO 14 | Voltage divider required (5V -> 3.3V) |
| **Resistive Soil Moisture**| AOUT (Moisture ADC) | GPIO 34 | Analog input (ADC1, input only) |
| **Analog LDR Left** | A1 (Left Light ADC) | GPIO 32 | Analog input (0 = brightest, 4095 = dark) |
| **Analog LDR Right** | A2 (Right Light ADC)| GPIO 35 | Analog input (0 = brightest, 4095 = dark) |
| **Digital LDR Left** | D1 (Left Threshold) | GPIO 25 | Digital comparator threshold input |
| **Digital LDR Right** | D2 (Right Threshold)| GPIO 26 | Digital comparator threshold input |

---

## 2. Power Distribution

- **Motors & L298N:** Powered directly by a 2S Li-Po battery pack (7.4V – 8.4V) connected to L298N `VMS` and `GND`.
- **ESP32 & Sensors:** Powered via 5V regulated output from L298N onboard regulator into ESP32 `VIN` pin, or via 5V USB power bank.
- **Common Ground:** ESP32 `GND` and L298N `GND` **MUST** be tied together.

---

## 3. Voltage Divider on Sonar Echo
The HC-SR04 ultrasonic sensor operates at 5V logic. ESP32 GPIO pins are **not 5V tolerant**. A simple resistor divider is required on the `ECHO` line:
```text
HC-SR04 ECHO (5V) ---> [ 1.0 kΩ ] ---> ESP32 GPIO 14 (3.3V)
                                  |
                              [ 2.0 kΩ ]
                                  |
                                 GND
```

---

## 4. Firmware Flashing Instructions

1. Open `firmware/sprout_rover_firmware/sprout_rover_firmware.ino` in Arduino IDE.
2. Connect the laptop to the Wi-Fi network you want the robot to use. The ESP32 supports 2.4 GHz Wi-Fi, so make sure this network exposes a 2.4 GHz band. Copy `firmware/sprout_rover_firmware/secrets.example.h` to `secrets.h` and enter that same network's exact SSID and password:
   ```c
   #define WIFI_SSID "Your_Home_WiFi"
   #define WIFI_PASS "Your_WiFi_Password"
   ```
3. Select Board: **ESP32 Dev Module**.
4. Set Upload Speed: **921600**, CPU Frequency: **240MHz**.
5. Connect ESP32 via Micro-USB and click **Upload**.
6. Open Serial Monitor at 115200 baud and wait for the ESP32 to print its DHCP IP. It joins the laptop's Wi-Fi as a client and advertises `sprout-rover.local`; it does not create a separate hotspot. If credentials are wrong or the network is unavailable, it keeps waiting and the rover HTTP API will not be reachable until it joins the network.
7. In `config/local.yaml` or `.env`, set the rover address to `sprout-rover.local` (the default), or use the DHCP IP printed by the ESP32 if your network does not support mDNS.
