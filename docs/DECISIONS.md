# SPROUT Architectural Decision Records (ADRs)

## ADR 01: 100% Local Multi-Model Execution
- **Context:** Robotics demos frequently operate in unpredictable Wi-Fi environments, school halls, and outdoor exhibitions with captive portals or zero internet.
- **Decision:** Run all intelligence locally. SmolVLM and LiquidAI LFM 2.5 execute via local Ollama. Wake-word runs via ONNX Runtime (`kiwi.onnx`). Speech synthesis runs via local Piper neural engine.
- **Consequences:** Low latency (<50ms for face sync), complete privacy, and zero cloud API costs.

## ADR 02: Binary WebSocket Framing for Phone Ingress
- **Context:** Transmitting 720p uncropped video and 16 kHz PCM audio simultaneously from mobile Safari over WebRTC or Base64 JSON introduced high overhead, latency jitter, and iOS WebRTC audio renegotiation failures.
- **Decision:** Single WSS connection using a 1-byte opcode prefix:
  - `0x01` + JPEG bytes for video frames.
  - `0x02` + Int16 PCM bytes for audio chunks.
- **Consequences:** Clean 60 FPS face rendering with sub-50ms audio/video delivery and trivial binary dispatch in Python.

## ADR 03: Complete Eradication of PIR Sensor
- **Context:** The older prototype hardware used an unreliable PIR motion sensor that triggered false positive wakes due to motor vibration and ambient heat.
- **Decision:** Permanently purge the PIR sensor from firmware, schemas, REST APIs, telemetry, and documentation. Person detection is handled by the camera using native Cactus Mirage perception.
- **Consequences:** Cleaner firmware, zero false-trigger wake cycles, and physically uncluttered rover wiring.

## ADR 04: Disarmed-by-Default and 1200ms Hardware Watchdog
- **Context:** Unsupervised rover movement during boot or connection dropouts poses physical safety risks to tabletop equipment and potted plants.
- **Decision:** Rover motors initialize DISARMED. Commands require explicit user arming. Stale telemetry (>1.0s) triggers emergency stop on the host, while ESP32 firmware includes a 1200ms hardware watchdog that shuts off motor PWM if packets stall.
- **Consequences:** Fail-safe operation under all network partition and host crash scenarios.

## ADR 05: Dialogue Uniqueness Metric
- **Context:** Small language models can fall into repetitive phrasing loops when prompted repeatedly with similar scene observations.
- **Decision:** Dual-metric novelty gate using `difflib.SequenceMatcher` (<0.60) and word-level trigram Jaccard similarity (<0.30) against a rolling memory of 15 recent utterances.
- **Consequences:** High behavioral variety, preventing robotic phrase repetition.
