# Changelog

All notable changes to the SPROUT robotics platform will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.1.0] - 2026-11-29

### Added
- **Unified Runtime:** Single FastAPI application running over HTTPS on port 8443 with self-signed certificate generation and LAN IP detection.
- **Unified Phone Node:** iPhone frontend at `/phone` displaying Sprout's vector face, active `Listening` badge, and real-time speech captions.
- **Binary Media WebSockets:** Combined JPEG camera frames (`0x01`) and 16 kHz mono Int16 PCM audio (`0x02`) streaming.
- **Mission Dashboard:** Complete 8-tab laptop operator console for Mission, Phone, Vision, Voice, Rover, Face, Brain, and System diagnostics.
- **Simulation Environment:** Virtual rover pose, 2D obstacle arena, draggable sun lamp, and simulated LDR/sonar/moisture physics.
- **Firmware Modernization:** ESP32-S Arduino sketch with Wi-Fi Station (STA) client mode on the laptop's Wi-Fi, 1200ms motor command watchdog, `/info` metadata, and complete removal of PIR sensor. The rover does not host an access point.
- **Deterministic Behavior Engine:** Hysteresis-backed moisture triggers, sun-seeking with 5s dwell timer, lonely monologues, and visual human/plant judging.
- **Voice System:** Pluggable `PhoneAudioSource` and `LaptopMicSource`, custom openWakeWord `KIWI` detector, Silero VAD, Whistle STT, and Piper TTS.
- **Full CLI:** `run`, `sim`, `doctor`, `models`, `bench`, and `test` subcommands.
