# SPROUT Master Engineering & Operational Manual

```text
  ____  ____  ____   ___  _   _ _____ 
 / ___||  _ \|  _ \ / _ \| | | |_   _|
 \___ \| |_) | |_) | | | | | | | | |  
  ___) |  __/|  _ <| |_| | |_| | | |  
 |____/|_|   |_| \_\\___/ \___/  |_|  
 AUTONOMOUS PLANT-PET ROVER PLATFORM
```

This manual is the single source of truth for operating, maintaining, debugging, and extending the SPROUT robot.

---

## 1. System Architecture & Component Mapping

SPROUT divides computational responsibilities across three dedicated hardware nodes:

```mermaid
flowchart TD
    subgraph RoverNode ["ESP32-S Rover Node (shared Wi-Fi)"]
        HCSR04["HC-SR04 Sonar (GPIO 12/14)"]
        Moist["Moisture Probe (GPIO 34)"]
        LDRs["Dual Analog LDR (GPIO 32/35)"]
        L298N["L298N 4WD Motor Driver (PWM GPIO 5/23)"]
        RoverWatchdog["1200ms Safety Watchdog"]
        HCSR04 --> RoverWatchdog
        Moist --> RoverWatchdog
        LDRs --> RoverWatchdog
        RoverWatchdog --> L298N
    end

    subgraph PhoneNode ["Phone Head Node (:8443/phone)"]
        CamPreview["Native 720p 16:9 Camera"]
        MicInput["16 kHz Int16 Mono Audio"]
        SVGPlant["Vector Plant Face (25 Emotions)"]
        AudioSpeaker["WebAudio Player & Captions"]
    end

    subgraph LaptopNode ["Laptop Brain Node (:8443)"]
        Server["Unified FastAPI Server"]
        FrameBuf["PhoneFrameSource (Latest-Frame Buffer)"]
        AudioBuf["PhoneAudioSource (VAD Ring Buffer)"]
        
        MirageEngine["Cactus Mirage Perception"]
        LightEngine["OpenCV Light Intelligence"]
        VLM["SmolVLM Visual Observer (Ollama)"]
        Personality["LFM 2.5 Dialogue Generator (Ollama)"]
        WakeWord["openWakeWord 'KIWI' (ONNX)"]
        TTS["Piper Neural TTS Engine"]
        BehaviorLoop["Deterministic 10 Hz State Machine"]
        DashboardUI["8-Tab Command Dashboard"]
    end

    CamPreview -->|WSS 0x01 JPEG| FrameBuf
    MicInput -->|WSS 0x02 PCM| AudioBuf
    FrameBuf --> MirageEngine & LightEngine
    AudioBuf --> WakeWord
    MirageEngine & LightEngine --> VLM
    VLM --> Personality
    Personality --> TTS
    TTS -->|WSS speak| AudioSpeaker & SVGPlant
    BehaviorLoop <-->|HTTP /move & /sensors| RoverWatchdog
    BehaviorLoop <--> Server
    Server <--> DashboardUI
```

---

## 2. Hardware Build & Pinout Specification

### 2.1 Microcontroller Pin Mapping
- **Board:** NodeMCU ESP32-S (30-pin)
- **Firmware Path:** `firmware/sprout_rover_firmware/sprout_rover_firmware.ino`

| Component | Pin Function | ESP32 GPIO | Logic Level | Notes |
| :--- | :--- | :--- | :--- | :--- |
| **L298N In 1** | Left Forward | GPIO 18 | 3.3V | Direction |
| **L298N In 2** | Left Backward | GPIO 19 | 3.3V | Direction |
| **L298N In 3** | Right Forward | GPIO 21 | 3.3V | Direction |
| **L298N In 4** | Right Backward | GPIO 22 | 3.3V | Direction |
| **L298N ENA** | Left Speed PWM | GPIO 5 | 3.3V | PWM Channel 0 |
| **L298N ENB** | Right Speed PWM | GPIO 23 | 3.3V | PWM Channel 1 |
| **HC-SR04 Trig** | Ultrasonic Trigger | GPIO 12 | 3.3V | 10µs pulse |
| **HC-SR04 Echo** | Ultrasonic Return | GPIO 14 | 3.3V | **Requires 1k/2k resistor divider** |
| **Moisture Sensor** | Soil Moisture ADC | GPIO 34 | 0-3.3V | ADC1 Channel 6 |
| **Left LDR** | Left Light ADC (A1) | GPIO 32 | 0-3.3V | ADC1 Channel 4 |
| **Right LDR** | Right Light ADC (A2)| GPIO 35 | 0-3.3V | ADC1 Channel 7 |
| **Digital LDR L** | Left Threshold (D1) | GPIO 25 | 3.3V | Comparator output |
| **Digital LDR R** | Right Threshold (D2)| GPIO 26 | 3.3V | Comparator output |

> [!CAUTION]
> **PIR SENSOR NOTICE:**
> The PIR sensor, servo motor, and candy dispenser have been **permanently eliminated**. Connecting a PIR sensor will cause pin conflicts and trigger false wake cycles.

---

## 3. Network Configuration & Wi-Fi Setup

The laptop and ESP32 rover must join the same local 2.4 GHz Wi-Fi network. Copy `firmware/sprout_rover_firmware/secrets.example.h` to `secrets.h`, then enter the same SSID and password used to connect the laptop. The ESP32 runs in Wi-Fi station mode only; it does not host a separate access point.

After joining the network, the rover advertises `http://sprout-rover.local/` through mDNS. If the router does not support mDNS, set `rover.ip` in `config/local.yaml` (or `ROVER_IP` in `.env`) to the DHCP IP printed in Serial Monitor at 115200 baud. The firmware waits for Wi-Fi and retries automatically if the network is temporarily unavailable.

### 3.1 SSL Certificate & Mobile Safari Trust
The laptop server runs on `https://<LAN_IP>:8443`. Modern mobile browsers require granting explicit permission for self-signed certificates:
1. Open mobile Safari / Chrome on your phone and navigate to `https://<LAN_IP>:8443/phone`.
2. Tap **Show Details** -> **Visit this website**.
3. Tap **Visit Website** to confirm.
4. When prompted, tap **Allow** for Camera and Microphone permissions.
5. Tap anywhere on Sprout's animated face to start the WebAudio context.

---

## 4. Autonomous Life Engine State Machine

The behavior engine executes deterministically at 10 Hz (`sprout/brain/behavior.py`). States are strictly prioritized:

| Priority | State Name | Action | Transition Trigger | Face Emotion |
| :---: | :--- | :---: | :--- | :--- |
| **1 (Safety)** | `E_STOP` | `S` | Emergency stop pressed, stale telemetry (>1.0s) | `scared` |
| **1 (Safety)** | `DISARMED` | `S` | Motors disarmed or mission inactive | `idle` |
| **2 (Speech)** | `LISTENING` | `S` | User said "KIWI" / Speech recording active | `listening` |
| **2 (Speech)** | `SPEAKING` | `S` | Sprout voice synthesis active | `speaking` |
| **3 (Thirst)** | `SEEK_HUMAN` | `F/L/R`| Soil moisture < 30% (`is_thirsty == True`) | `dying` |
| **3 (Thirst)** | `BEG` | `S` | Approached human within 35 cm while thirsty | `begging` |
| **3 (Thirst)** | `RECOVERED` | `S` | Soil watered (`is_thirsty == False` after beg) | `recovered` |
| **4 (Sunlight)**| `SEEK_SUN` | `F/L/R`| Daytime, seeking light direction centroid | `excited` |
| **4 (Sunlight)**| `SIT_IN_SUN`| `S` | Light level > 0.70; 5.0s dwell countdown | `love` |
| **5 (Wander)** | `WANDER` | `F/L/R`| Sun dwell satisfied; normal daytime exploration | `playful` |
| **5 (Wander)** | `LONELY` | `S` | No human seen for >30.0s | `lonely` |
| **5 (Night)** | `WANDER` | `F/L/R`| Night mode active (`force_off`); slow quiet patrol| `sleepy` |

---

## 5. Message Dictionary & Protocols

### 5.1 Face Protocol (Server -> Phone WSS)
| Message Type | Fields | Purpose |
| :--- | :--- | :--- |
| `emotion` | `emotion: str`, `duration: float` | Sets 1 of 25 canonical facial expressions |
| `speak` | `id`, `text`, `audio_url`, `emotion`, `duration` | Synchronous audio playback, lip-sync, and captions |
| `listening`| `active: bool` | Toggles on-screen `Listening` indicator |
| `parameters`| `parameters: dict` | Direct numeric control over 18 SVG rig parameters |
| `action` | `action: str` | Triggers physical actions: `blink`, `bounce`, `wobble` |
| `look` | `x: float`, `y: float` | Gaze direction (-1.0 to +1.0) |

### 5.2 Phone Ingress Binary Protocol (Phone -> Server WSS)
- **`0x01` + JPEG bytes:** 1280x720 16:9 uncropped camera frame.
- **`0x02` + PCM bytes:** 16,000 Hz, 16-bit mono Little-Endian signed PCM audio.

### 5.3 Rover HTTP API (Laptop -> ESP32)
- `GET /move?dir=F|B|L|R|S`: Sets motor direction.
- `GET /speed?val=0..255`: Sets motor PWM speed.
- `GET /sensors`: Returns JSON telemetry payload (dist, moist, a1, a2, d1, d2, ts).
- `GET /info`: Returns firmware metadata, Wi-Fi mode, IP, and watchdog status.

---

## 6. Calibration Procedures

### 6.1 Soil Moisture Calibration
1. Open the laptop dashboard to Tab 5: **Rover & Sim**.
2. Hold the soil moisture probe in dry ambient air. Note the raw ADC reading (typically ~2800).
3. Click **Set Current as Dry (Air)**.
4. Submerge the sensor up to the marked line in a glass of water. Note the raw ADC reading (typically ~1400).
5. Click **Set Current as Wet (Water)**.
6. The calibrator instantly scales raw ADC to 0.0% – 100.0% moisture.

### 6.2 Dual LDR Light Calibration
The rover calculates light direction using differential analog readings:
$$\text{LDR Error} = \frac{A_2 - A_1}{\max(1.0, A_1 + A_2)}$$
Where $A_1$ is the left LDR and $A_2$ is the right LDR. An error of `+0.3` steers right, `-0.3` steers left, and `abs(error) < 0.2` moves forward.

---

## 7. Troubleshooting Guide

| Problem | Root Cause | Solution |
| :--- | :--- | :--- |
| **Phone camera stream black** | Browser permission denied or self-signed cert untrusted | Re-open `https://<LAN_IP>:8443/phone`, accept certificate, and tap "Allow" for camera. |
| **No audio output from phone** | iOS AudioContext locked | Tap anywhere on Sprout's vector face to unlock audio. |
| **Motors do not move** | Motors start DISARMED by default | Click the **ARM MOTORS** button on the dashboard or run `POST /api/rover/arm`. |
| **Rover halts after 1 second** | Telemetry stale (>1.0s) or Wi-Fi dropped | Check rover Wi-Fi connection and verify `/sensors` endpoint responds. |
| **Ollama model missing error** | SmolVLM or LFM 2.5 not pulled | Run `ollama run hf.co/ggml-org/SmolVLM-256M-Instruct-GGUF:Q8_0` and `ollama run LiquidAI/lfm2.5-1.2b-instruct:latest`. |
| **Cactus Mirage import error** | `cactus-compute` missing | Ensure `pip install cactus-compute==4.2.7` is installed in your Python environment. |
