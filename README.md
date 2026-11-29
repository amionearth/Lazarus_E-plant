# SPROUT — Autonomous Plant-Pet Rover

[![Python 3.11+](https://img.shields.io/badge/python-3.11+-blue.svg)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Tests: 68 Passed](https://img.shields.io/badge/Tests-68%20Passed-brightgreen.svg)]()
[![Hardware: ESP32 4WD](https://img.shields.io/badge/Hardware-ESP32%204WD-orange.svg)]()
[![Ollama: SmolVLM + LFM2.5](https://img.shields.io/badge/Ollama-100%25%20Local-purple.svg)]()

SPROUT is a fully autonomous, 100% locally executing plant-pet rover platform. It combines autonomous 4WD navigation, a vector-based affective facial display on iPhone, a 7-worker computer vision pipeline, custom acoustic wake-word interaction ("KIWI"), and deterministic behavior loops.

```text
       🌱 SPROUT PLATFORM ARCHITECTURE
 ┌──────────────────────────────────────────┐
 │           IPHONE FRONT NODE              │
 │  • Vector Character Face (60 FPS SVG)    │
 │  • Front Camera Frame Stream (WSS)       │
 │  • 16 kHz PCM Mono Microphone Audio      │
 │  • Synchronized Spoken Audio & Captions  │
 └────────────────────┬─────────────────────┘
                      │ WSS (Port 8443)
 ┌────────────────────▼─────────────────────┐
 │       SPROUT LAPTOP BRAIN (Local)        │
 │  • Unified FastAPI / Uvicorn Server      │
 │  • Cactus Mirage & OpenCV Perception     │
 │  • SmolVLM Structured Visual Analysis    │
 │  • LiquidAI LFM-2.5 Personality Engine   │
 │  • openWakeWord ("KIWI") & Whistle STT   │
 │  • Piper Neural TTS & Speech Queue       │
 │  • Deterministic Behavior State Machine  │
 │  • Laptop Mission & Telemetry Dashboard  │
 └────────────────────┬─────────────────────┘
                      │ Wi-Fi HTTP REST (10 Hz)
 ┌────────────────────▼─────────────────────┐
 │       ESP32 4WD ROVER CHASSIS            │
 │  • Skid-Steer L298N Dual H-Bridge        │
 │  • HC-SR04 Sonar (Median Filter)         │
 │  • Dual Analog & Digital LDRs            │
 │  • Soil Moisture ADC Probe               │
 │  • 1200ms Motor Heartbeat Watchdog       │
 └──────────────────────────────────────────┘
```

---

## Key Capabilities

1. **Affective Vector Plant Character:** 25 emotions and operational presets, 18 real-time physical parameters (blinking, breathing, gaze, bounce, wobbling), responsive lip-sync, running edge-to-edge on iPhone Safari.
2. **Unified Local Server:** Single HTTPS server on port `8443` hosting the Phone display, 8-Tab Mission Control Dashboard, Dataset Studio, and real-time WebSockets.
3. **Continuous Perception:** Cactus Mirage human and plant detection, OpenCV dynamic light tracking and intensity heatmaps, subject stability gating, and SmolVLM visual observation.
4. **Local Acoustic Pipeline:** 100% offline acoustic loop with custom openWakeWord `KIWI` detector, Silero VAD, Whistle STT, Piper neural voice synthesis, and hardware-level echo suppression.
5. **Deterministic Autonomous Autonomy:** Sun-seeking with 5-second dwell verification, night wandering, water-seeking with human approach and begging, plant jealousy roasts, and dramatic loneliness monologues.
6. **Hardware-Safe Drivetrain:** Motors start disarmed, fail-safe motor command watchdog (`CMD_TIMEOUT_MS = 1200`), auto-stop on stale telemetry (>1.0s) or disconnect, and always-visible emergency stop (E-STOP). No PIR sensor, servo, or candy dispenser.

---

## Bill of Materials (Hardware)

| Subsystem | Component | Specifications |
| :--- | :--- | :--- |
| **Microcontroller** | ESP32-S NodeMCU | 240MHz dual-core, 4MB Flash, Wi-Fi 802.11 b/g/n |
| **Chassis** | 4WD Robot Car Chassis | 4x TT DC Gear Motors (1:48 gear ratio) |
| **Motor Driver** | L298N Dual H-Bridge | Peak 2A per channel, onboard 5V regulator |
| **Obstacle Sensor** | HC-SR04 Ultrasonic | 2cm - 400cm range, 15-degree cone |
| **Light Sensors** | 2x Analog Photoresistors (LDR) | 5528 LDRs with 10k pull-down resistors |
| **Soil Moisture** | Resistive Soil Moisture Sensor | 0 - 3.3V analog output |
| **Phone Head** | iPhone / Android Smartphone | Runs mobile browser for camera, mic, and face |
| **Power** | 7.4V Li-Po (2S) or 6x AA Battery Pack | High-current battery for motor driver |

---

## Quick Start Guide

### 1. Verification & Diagnostics
Run the automated system doctor to verify dependencies and local models:
```powershell
python -m sprout doctor
python -m sprout models
```

### 2. Simulation Mode (No Physical Hardware Needed)
Launch the full simulation environment with virtual 2D arena and draggable sun lamp:
```powershell
python -m sprout sim
```
- Open **Laptop Dashboard**: `https://localhost:8443/`
- Open **Virtual Phone Face**: `https://localhost:8443/phone`

### 3. Real Robot Mode
Launch the unified server for physical rover operation:
```powershell
python -m sprout run
```
- Open `https://localhost:8443/` on your laptop.
- Open `https://<LAN_IP>:8443/phone` on your smartphone and tap to unlock audio.

### 4. Running Benchmarks & Tests
```powershell
python -m sprout bench
python -m sprout test
```

---

## Repository Documentation

- **[WORKING.md](WORKING.md):** Complete end-to-end operational manual, system architecture, message dictionary, troubleshooting, and calibration guide.
- **[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md):** High-level multi-node architecture and safety invariant specifications.
- **[docs/API.md](docs/API.md):** Comprehensive REST and WebSocket API specification.
- **[docs/PIPELINE_CONTRACT.md](docs/PIPELINE_CONTRACT.md):** Typed data handover schema for perception, vision, and speech.
- **[docs/ESP32_WIRING.md](docs/ESP32_WIRING.md):** Complete hardware pinout, power distribution, and firmware upload guide.
- **[docs/FIELD_SETUP.md](docs/FIELD_SETUP.md):** 10-minute field checklist for demo day.
- **[docs/DECISIONS.md](docs/DECISIONS.md):** Architectural decision records (ADRs).
- **[docs/PROVENANCE.md](docs/PROVENANCE.md):** Source module lineage and audit trail.
- **[docs/CHANGES.md](docs/CHANGES.md):** Detailed log of modifications made during integration.

---

## License

This project is licensed under the terms described in [LICENSE](LICENSE).
