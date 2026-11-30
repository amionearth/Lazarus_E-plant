# SPROUT System Architecture

## 1. High-Level System Overview

SPROUT is a locally executing, multimodal autonomous plant-pet rover. The system is split across three physical computing nodes communicating over a local Wi-Fi network:

```mermaid
flowchart TD
    subgraph Rover ["ESP32-S Rover Node (shared local Wi-Fi)"]
        Sensors["HC-SR04 Sonar\nSoil Moisture ADC\nDual LDR (A1, A2, D1, D2)"]
        ESP_FW["Firmware Watchdog & HTTP Server\n(STA client only; same Wi-Fi as laptop)"]
        Motors["L298N Dual H-Bridge\n4WD Skid-Steer Motors"]
        Sensors --> ESP_FW
        ESP_FW --> Motors
    end

    subgraph Phone ["iPhone / Android Pet Head Node (WSS :8443)"]
        CamMic["Phone Camera (portrait 9:16)\nPhone Microphone (16 kHz PCM)"]
        FaceUI["Sprout Animated Vector Face\n(60 FPS Blinking, Gaze, Mouth Sync)"]
        AudioOut["AudioContext Playback & Captions"]
    end

    subgraph Laptop ["Laptop Brain & Server Node (:8443)"]
        CentralServer["Unified FastAPI Server (:8443)"]
        PhoneIngress["Binary WSS Ingress\n(0x01 JPEG, 0x02 PCM)"]
        
        subgraph VisionWorker ["Vision Pipeline (Async)"]
            Mirage["Native Cactus Mirage\n(Person & Plant Detection)"]
            LightIntel["OpenCV Light Intelligence\n(Heatmap & Direction Centroid)"]
            SmolVLM["SmolVLM-256M-Instruct\n(Structured Visual Condition)"]
        end

        subgraph BrainWorker ["Behavior & Intelligence"]
            StateEngine["Behavior Engine\n(Deterministic 10 Hz State Machine)"]
            SpeechMgr["Speech Manager\n(Prioritized Output Queue)"]
            LFM["LiquidAI LFM 2.5 1.2B\n(Personality & Dialogue Generation)"]
            Novelty["Uniqueness Checker\n(difflib + word trigram Jaccard)"]
        end

        subgraph VoiceWorker ["Voice Pipeline"]
            KWW["openWakeWord (kiwi.onnx)"]
            VAD["Silero VAD (16 kHz Mono)"]
            Piper["Piper Neural TTS\n(en_US-lessac-medium)"]
        end

        Dashboard["8-Tab Command Dashboard\n(WebSocket Telemetry Stream)"]
    end

    CamMic -->|Binary WSS 0x01/0x02| PhoneIngress
    PhoneIngress --> VisionWorker
    PhoneIngress --> VoiceWorker
    VisionWorker --> BrainWorker
    VoiceWorker --> BrainWorker
    ESP_FW <-->|HTTP Telemetry & Commands| StateEngine
    BrainWorker --> CentralServer
    CentralServer -->|WSS JSON & Audio| FaceUI
    CentralServer -->|WSS JSON & Audio| AudioOut
    CentralServer <-->|Live Telemetry / Control| Dashboard
```

---

## 2. Asynchronous Worker Pipelines

### 2.1 Video Ingestion & Latest-Frame Buffering
- **Camera Frame Rate:** Uncropped portrait frame stream targeting a 9:16 aspect ratio (720x1280 ideal). If the phone camera supplies a landscape frame, the phone client rotates the full frame to portrait without cropping.
- **Protocol:** Binary WebSocket frame starting with byte `0x01`, followed immediately by raw JPEG payload. The laptop preview keeps the portrait aspect ratio and uses `object-fit: contain`.
- **Buffer Contract:** `PhoneFrameSource` drops old unconsumed frames in O(1) time without blocking ingress. Memory consumption is capped to 1 image in RAM.

### 2.2 Audio Ingestion & Acoustic Segmentation
- **Audio Format:** 16,000 Hz, 16-bit signed integer, 1 channel (mono) PCM.
- **Protocol:** Binary WebSocket frame starting with byte `0x02`, followed by raw Little-Endian PCM audio chunks.
- **Buffer Contract:** Pre-roll circular ring buffer (2000ms), Silero VAD segmenter, openWakeWord model targeting `KIWI`.

### 2.3 Rover Hardware & Simulation Layer
- **Fail-Safe Mechanism:** Motors start DISARMED. Any communication loss or stale telemetry exceeding 1.0 second immediately halts movement (`GET /move?dir=S`).
- **Hardware Watchdog:** Firmware watchdog auto-stops motors if no valid command is received within 1200ms.
- **Simulation Mode:** `SimRover` offers a drop-in physics replacement with simulated raycast sonar, differential LDR readings based on a draggable 2D virtual sun lamp, and virtual arena obstacles.

---

## 3. Strict Safety Invariants

1. **DISARMED at Boot:** All rover drivers must initialize in a disarmed state. Manual user confirmation via API or Dashboard is mandatory to arm motors.
2. **Persistent E-STOP:** The red emergency stop button is always visible across all tabs and bound to the spacebar. Triggering E-STOP instantly cuts off motor PWM, sets the internal e-stop flag, and stops the autonomous behavior loop.
3. **No Cloud Dependency:** 100% of perception, wake-word detection, speech synthesis, vision language processing, and dialogue generation runs on localhost.
4. **Complete PIR Eradication:** The PIR motion sensor was permanently purged from all hardware definitions, schemas, telemetry payloads, firmware sketches, and behavior trees.
