# SPROUT Reverification

**Date:** 2026-11-29  
**Target:** `SPROUT_MASTER`  
**Source:** `../kiwi` (read-only)

## Automated verification

| Check | Result |
|---|---|
| `scripts/verify_all.ps1` | PASS |
| System doctor | PASS: Python 3.12.10, Cactus Mirage 4.2.7, OpenCV, openWakeWord/Silero packages, Piper, KIWI ONNX model, TLS certificates |
| Ollama model audit | PASS: local service reachable; required SmolVLM and LiquidAI LFM model tags installed (21 local models found) |
| Pytest | PASS: 68 tests |
| JavaScript parse checks | PASS: phone client, audio worklet, original face engine, original face integration |
| `git diff --check` | PASS |
| Simulation server startup | PASS: HTTPS server started on port 8443; behavior engine, speech queue, and phone audio receiver started |

## Reverified phone and laptop data path

1. `/phone` loads the original emotion definitions, animation engine, and public face integration API.
2. A user tap starts the 60 FPS face, unlocks Web Audio, requests camera and microphone access, and opens `/ws/phone` over WSS.
3. Camera JPEGs target portrait 9:16 (720x1280 ideal), rotate the full image if the sensor returns landscape, and use the `0x01` frame prefix. The server keeps the newest frame for `/api/camera/frame`, which the portrait dashboard Vision preview polls without cropping.
4. The AudioWorklet resamples microphone input to 16 kHz mono Int16 PCM, sends 1280-sample chunks with the `0x02` prefix, and stays muted at the output to avoid echo.
5. The server reports permissions, selected camera dimensions, audio packet count, peak level, and last-packet age to the laptop Phone tab. Phone PCM enters a bounded background queue for KIWI detection, local Whistle transcription, rule-based response generation, Piper synthesis, and playback completion signaling.
6. When combined camera and microphone permission fails, the phone retries camera-only and reports microphone unavailability.

## Not physically verified

- No physical iPhone/Android Safari session was available to confirm that this device grants camera/microphone permission, emits live media, and plays Piper audio.
- The ESP32 rover and sensors were not connected; hardware motor and sensor behavior remains unverified. Simulation and software safety tests pass.
- Phone voice recognition and spoken response were not exercised with a real utterance in this verification run. Local model/package presence and protocol paths were verified; actual recognition depends on the installed native Cactus Whistle runtime and phone permissions.
