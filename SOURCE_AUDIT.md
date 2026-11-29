# SPROUT Master Source Audit

**Date of Audit:** 2026-11-29  
**Platform:** AMD Ryzen 5 7520U, Windows 11 64-bit, Python 3.12.10  
**Audit Scope:** Original codebase modules in `SOURCE_ROOT` (`../kiwi`) integrated into `SPROUT_MASTER`.

---

## 1. Discovered Source Modules

| Module Directory | Role / Subsystem | Primary Source Files | Original Status |
| :--- | :--- | :--- | :--- |
| `ESP/` | 4WD Rover microcontroller firmware | `ESP/esp32.c` | Functional Arduino sketch (saved as `.c`); SoftAP at 192.168.4.1; contains PIR, HC-SR04, moisture, 4 LDRs; lacks watchdog and STA mode. |
| `face-animation/` | 25-emotion vector face renderer & protocol | `animations.js`, `emotions.js`, `integration.js`, `sprout.svg`, `style.css`, `index.html`, `terminal_server.py` | Fully functional 60 FPS SVG engine; 6-message WebSocket protocol; standalone diagnostic and face UI. |
| `phone-test-lab/` | iPhone sensor node & HTTPS server | `backend/server.py`, `backend/websocket_manager.py`, `backend/diagnostics.py`, `frontend/index.html` | Working self-signed TLS cert generation, LAN IP detection, QR code generation, iOS AudioContext unlock, media recorder permission handling. |
| `sprout-voice-lab-train/` | Acoustic perception, wake-word, STT, TTS | `backend/audio_manager.py`, `backend/dialog_manager.py`, `engines/wakeword/`, `engines/stt/`, `engines/tts/`, `models/kiwi.onnx` | Custom openWakeWord "KIWI" model, Silero VAD, Whistle STT, Piper TTS (`en_US-lessac-medium`), sounddevice input/output. |
| `sprout_test_windows11(3)/` | 7-worker visual perception & personality | `sprout_test/camera_receiver.py`, `mirage_detector.py`, `light.py`, `event_manager.py`, `vlm.py`, `llm.py`, `webapp.py`, `tests/` | Verified with 44 passing unit tests; native `cactus-compute 4.2.7`, OpenCV light heatmap, Ollama SmolVLM and LFM models. |

---

## 2. Model Discovery & Verification

Local Ollama instance at `http://127.0.0.1:11434` was audited:
- `hf.co/ggml-org/SmolVLM-256M-Instruct-GGUF:Q8_0` — **Present** (278 MB)
- `LiquidAI/lfm2.5-1.2b-instruct:latest` — **Present** (730 MB)

Local ONNX Voice Models in `sprout-voice-lab-train/models`:
- `kiwi.onnx` & `kiwi.onnx.data` — **Present** (custom trained openWakeWord model)
- `en_US-lessac-medium.onnx` & `.json` — **Present** (Piper neural TTS)

---

## 3. Discovered Discrepancies & Resolutions

1. **Firmware Extension & PIR:**
   - Source: `ESP/esp32.c` is an Arduino sketch, not pure C.
   - Requirement: Copy to `firmware/sprout_rover_firmware/sprout_rover_firmware.ino`.
   - PIR Sensor Removal: Rule 7 strictly mandates removal of PIR GPIO22, PIR reads, PIR fields from JSON telemetry, and PIR dashboard badges.
   - Safety: Add Wi-Fi Station (STA) mode with fallback to SoftAP, motor command watchdog (`CMD_TIMEOUT_MS = 1200`), `/info` endpoint.

2. **Phone UI Separation:**
   - Source: `phone-test-lab/frontend/index.html` contains an 8-tab diagnostic panel.
   - Requirement: The iPhone screen must ONLY show Sprout's animated face, `Listening` status when active, and current spoken caption. All test/diagnostic panels move to the laptop dashboard.

3. **Audio Ingestion:**
   - Source: `sprout-voice-lab-train/backend/audio_manager.py` captures via local `sounddevice` microphone.
   - Requirement: Support `PhoneAudioSource` (16 kHz PCM over binary WebSocket from iPhone) alongside `LaptopMicSource` fallback.

4. **Port Consolidation:**
   - Source: Individual modules ran on ports 8000, 8443, 8765, etc.
   - Requirement: Unified application serves HTTPS and WebSockets exclusively on port `8443`.

---

## 4. Exclusion Inventory (Do Not Copy)

- Virtual environments: `.venv/`, `venv/`
- Bytecode: `__pycache__/`, `*.pyc`
- Node dependencies: `node_modules/`
- Git repositories: `.git/` in source subdirectories
- Ephemeral databases: `database.sqlite` (0 bytes)
- Crash logs: `sprout_crash.log` (107 KB)
- Ephemeral recordings/outputs: `recordings/`, `outputs/`, `screenshots/`, `logs/`
- Heavy weights/archives: `weights/yolo26n.pt`, `sprout_test_windows11(3).rar`
