# SPROUT Codebase Provenance Tracking

This document records the exact origin, target location, transfer status, and rationale for every component integrated into `SPROUT_MASTER`.

## Module Mapping Table

| Original Source Path | New Target Path | Status | Changes & Integration Notes |
| :--- | :--- | :--- | :--- |
| `sprout_test_windows11(3)/sprout_test/` | `sprout/vision/` | Copied & Edited | Refactored imports to `sprout.vision`, camera frame source integration from Phone WebSockets, preserved Cactus Mirage and OpenCV Light algorithms. |
| `sprout_test_windows11(3)/tests/` | `tests/vision/` | Copied & Edited | Updated imports to test `sprout.vision` instead of `sprout_test`. All 44 tests preserved. |
| `sprout_test_windows11(3)/prompts/` | `prompts/` | Copied & Edited | VLM and LLM system prompts structured for Sprout personality and visual schema. |
| `sprout_test_windows11(3)/banks.yaml` | `config/banks.yaml` | Copied Verbatim | Uniqueness constraint banks, scenario phrases, fallback dialogue. |
| `sprout_test_windows11(3)/config.yaml` | `config/default.yaml` | Copied & Edited | Consolidated server, vision, voice, rover, and behavior config. |
| `sprout-voice-lab-train/backend/audio_manager.py` | `sprout/voice/audio_manager.py` | Copied & Edited | Added pluggable `PhoneAudioSource` and `LaptopMicSource`, unified audio pipeline. |
| `sprout-voice-lab-train/backend/dialog_manager.py` | `sprout/voice/dialog_manager.py` | Copied Verbatim | Offline rule-based fallback dialog manager. |
| `sprout-voice-lab-train/backend/kiwi_trainer.py` | `sprout/voice/kiwi_trainer.py` | Copied & Edited | Adapted paths for `/trainer` dataset studio. |
| `sprout-voice-lab-train/backend/resource_monitor.py`| `sprout/core/resource_monitor.py`| Copied Verbatim | System CPU/RAM tracking. |
| `sprout-voice-lab-train/engines/` | `sprout/voice/engines/` | Copied & Edited | Preserved Whistle STT, Piper TTS, Kokoro/TinyVoca, openWakeWord Kiwi engine. |
| `sprout-voice-lab-train/models/kiwi.onnx` | `models/kiwi.onnx` | Copied Verbatim | Trained KIWI openWakeWord model. |
| `face-animation/sprout.svg` | `web/phone/face/sprout.svg` | Copied Verbatim | Character vector rig. |
| `face-animation/animations.js` | `web/phone/face/animations.js` | Copied Verbatim | 60 FPS animation loop, 18 params, physics. |
| `face-animation/emotions.js` | `web/phone/face/emotions.js` | Copied Verbatim | 25 emotion and operational presets. |
| `face-animation/integration.js` | `web/phone/face/integration.js` | Copied & Edited | Adapted to connect to unified `/ws/phone` protocol; hides developer panel on phone. |
| `face-animation/style.css` | `web/phone/face/style.css` | Copied Verbatim | Responsive character styling. |
| `face-animation/terminal_server.py` | `sprout/face/face_bridge.py` | Copied & Edited | Integrated 6-message protocol into unified FastAPI backend. |
| `phone-test-lab/backend/server.py` | `sprout/core/certs.py`, `sprout/server/` | Copied & Edited | Ported self-signed TLS cert generation and LAN IP detection. |
| `phone-test-lab/backend/websocket_manager.py` | `sprout/phone/` | Copied & Edited | Integrated into binary WSS camera and audio transport. |
| `phone-test-lab/frontend/` | `web/dashboard/` & `web/phone/` | Split & Adapted | AudioContext unlock & permissions to `phone.js`; diagnostic widgets to Laptop Dashboard Phone tab. |
| `phone-test-lab/frontend/camera.js`, `microphone.js` | `web/phone/phone.js`, `web/phone/audio-worklet.js` | Adapted | Preserved user-gesture permission startup and native camera sizing; uses AudioWorklet 16 kHz PCM transport rather than the source lab's diagnostic capture path. |
| `sprout-voice-lab-train/engines/wakeword/openwakeword.py`, `engines/stt/whistle.py`, `engines/tts/piper.py` | `sprout/voice/phone_pipeline.py`, `sprout/server/app.py` | Integrated | Phone PCM is queued off the server event loop, checked for KIWI, transcribed with local Whistle, answered with the local rule responder, synthesized by Piper, and delivered back to the phone. |
| `ESP/esp32.c` | `firmware/sprout_rover_firmware/sprout_rover_firmware.ino` | Copied & Edited | Converted to `.ino`, removed PIR, added shared-network STA client mode only, motor watchdog (`CMD_TIMEOUT_MS = 1200`), and `/info`. |
