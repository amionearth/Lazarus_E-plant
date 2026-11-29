# SPROUT Architecture & Integration Changes

This document details all technical rationale and modifications made when unifying original source modules into `SPROUT_MASTER`.

## 1. Safety & Rover Control
- **PIR Sensor Removal:** Rule 7 strictly prohibited PIR sensor hardware. Removed GPIO22 setup, readings, and telemetry fields from `sprout_rover_firmware.ino` and host-side models.
- **Motor Watchdog:** The original sketch ran motors indefinitely after receiving a movement command. Added a 1200 ms timeout watchdog that stops all motors if a fresh heartbeat command is not received within `CMD_TIMEOUT_MS`.
- **Dual-Mode Networking:** Original sketch only hosted a SoftAP (`ESP32-4WD-Rover`). Added STA connection to user's Wi-Fi network with graceful 10-second fallback to SoftAP. Added mDNS `sprout-rover.local` and `/info` metadata endpoint.
- **Fail-Safe Client:** Created `sprout.rover.esp_client.EspRoverClient` and `SimRover` adhering to identical interfaces. Enforced disarm on startup, auto-stop on disconnect, stale telemetry (>1.0s) motor cutoff, and instant E-STOP.

## 2. Phone Transport & Interface Separation
- **Strict UI Separation:** On iPhone (`web/phone/index.html`), only Sprout's vector face, the word `Listening` during active listening, and the current spoken speech caption are rendered. The 8-tab diagnostic laboratory from `phone-test-lab` was relocated to the Laptop Dashboard under the `Phone` tab.
- **Single Transport:** Retired redundant WebRTC signaling overhead in favor of high-performance binary WebSockets over WSS (`/ws/phone`):
  - `0x01` prefix: Full-resolution JPEG camera frames (latest-frame buffer).
  - `0x02` prefix: 16 kHz 16-bit mono Int16 PCM audio chunks (80ms / 1280 samples).

## 3. Vision & Personality Pipeline
- **Compact Handover Schema:** The VLM (`SmolVLM-256M-Instruct`) produces structured scene and subject observations. To maximize CPU responsiveness on Ryzen 5 7520U, LFM personality generation uses a compact JSON schema (`speech_text`, `emotion`, `intensity`), while `config/emotion_map.yaml` expands emotion into voice delivery (pitch, tempo, gain) and face animations.
- **Zero Field-of-View Cropping:** Phone camera stream is buffered and displayed at its native resolution and aspect ratio on the Laptop Dashboard preview, while a downscaled copy is provided only for VLM inference if necessary.

## 4. Voice Processing
- **Pluggable Audio Source:** Abstracted `sprout.voice.audio_manager.AudioSource` into `PhoneAudioSource` (streaming from iPhone) and `LaptopMicSource` (local `sounddevice`).
- **Echo & Feedback Protection:** Preserved 1600 ms echo cooldown, buffer flushing, and mic muting during TTS output.

## 5. Behavior Engine & Drives (Phase 6)
- **Deterministic Prioritized State Machine:** Implemented 10 Hz behavior loop in `sprout.brain.behavior.BehaviorEngine`. Strict priority hierarchy ensures safety (E-STOP/disarm/stale telemetry) overrides conversation, which overrides thirst/begging, which overrides sunlight dwell, which overrides wandering.
- **Sun Dwell Verification:** Added 5-second continuous dwell timer in sunlight before transitioning to wander.
- **Dual Novelty Checking:** Implemented `DialogueUniquenessChecker` using `difflib.SequenceMatcher` (<0.60) and word trigram Jaccard (<0.30) to eliminate dialogue repetition.

## 6. Unified 8-Tab Dashboard & Server Hardening (Phase 7)
- **Unified 8-Tab Master Dashboard:** Implemented responsive dark-themed dashboard covering Mission, Phone, Vision, Voice, Rover & Simulation, Face, Brain, and System tabs.
- **Simulation Arena:** Built interactive HTML5 2D canvas simulation displaying rover heading, sonar raycast, virtual obstacles, and draggable sun lamp.
- **Full Control REST API:** Exposed comprehensive control endpoints for rover movements, emergency stop, speed PWM, behavior mode toggles, moisture calibration wizard, face emotion triggering, and Piper neural speech.
- **System Doctor & Benchmarks:** Implemented `python -m sprout doctor` and `python -m sprout bench` evaluating latency across OpenCV light intelligence, Cactus Mirage perception, frame ingress, and dialogue novelty checking.

