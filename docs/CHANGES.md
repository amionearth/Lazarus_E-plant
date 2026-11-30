# SPROUT Architecture & Integration Changes

## Portrait Camera Feed and README Warning (2026-11-30)
- Changed the phone camera target to portrait 9:16 (720x1280 ideal) and rotate full landscape frames to portrait without cropping when a device supplies landscape sensor output.
- Changed the laptop Vision preview to a constrained 9:16 portrait window with `object-fit: contain`, and updated placeholder, labels, camera metrics defaults, and integration coverage.
- Added a README note explaining that the local self-signed HTTPS site can show a browser security warning.

## Shared Wi-Fi Rover Connection (2026-11-29)
- ESP32 firmware now joins the same 2.4 GHz Wi-Fi network as the laptop in STA mode only. Removed the standalone SoftAP fallback and its credentials.
- Firmware waits and retries until the configured network is available; it never starts the rover HTTP API on a private hotspot.
- Changed rover host defaults to `sprout-rover.local`, with DHCP IP configuration available when the router does not support mDNS.
- Updated setup, architecture, and operator documentation to require the laptop and rover to share the same local Wi-Fi network.

## Phone Head and Media Reverification (2026-11-29)
- Request camera and microphone permission synchronously from the initial user tap before awaiting AudioContext setup, preserving Safari's transient user activation; keep the start overlay available after failures so the user can retry.
- Restore the face petting gesture on pointer release so taps trigger the original rig's poke, blush, blink, and bounce behavior even when the developer panel is omitted.
- Loaded the preserved face module's `integration.js` on the phone page so its public `window.Sprout` API drives the original 60 FPS animation engine and six face protocol messages.
- Replaced ad-hoc microphone resampling with an AudioWorklet that emits 16 kHz mono Int16 PCM in 1280-sample chunks; camera frames keep the selected native camera dimensions and are sent through the same WSS socket.
- Added permission, native camera size, microphone frame count, signal peak, and freshness telemetry to `/api/status`, `/api/system/stats`, and the laptop Phone tab.
- Connected received phone PCM to a bounded background KIWI wake-word and Whistle transcription worker. Started the prioritized speech queue in the application lifecycle and wired Piper TTS plus phone playback completion back into the queue.
- Added camera-only permission fallback when microphone permission is denied, while reporting mic unavailability to the dashboard.
- Added regression coverage for original face/worklet asset delivery, permission telemetry, audio frame ingestion, and phone source metrics.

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

