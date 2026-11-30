# SPROUT REST and WebSocket API Reference

The unified SPROUT server operates over HTTPS/WSS on port `8443`.

---

## 1. REST Endpoints

### 1.1 Rover Hardware & Simulation Controls

#### `POST /api/rover/arm`
Arms rover motors.
- **Response:** `{"ok": true, "is_armed": true}`

#### `POST /api/rover/disarm`
Disarms rover motors and stops current movement.
- **Response:** `{"ok": true, "is_armed": false}`

#### `POST /api/rover/estop`
Activates emergency stop immediately. Motors stop, behavior halts, and face transitions to `scared`.
- **Response:** `{"ok": true, "is_estop": true}`

#### `POST /api/rover/reset-estop`
Clears emergency stop status. Motors remain disarmed until explicitly armed.
- **Response:** `{"ok": true, "is_estop": false}`

#### `POST /api/rover/move`
Commands rover movement.
- **Payload:** `{"dir": "F" | "B" | "L" | "R" | "S"}`
- **Response:** `{"ok": true, "dir": "F"}`

#### `POST /api/rover/speed`
Sets motor speed PWM (0 to 255).
- **Payload:** `{"speed": 200}`
- **Response:** `{"ok": true, "speed": 200}`

#### `GET /api/rover/telemetry`
Returns the latest rover sensor telemetry and simulation state if in simulation mode.
- **Response Example:**
```json
{
  "is_armed": true,
  "is_estop": false,
  "current_direction": "F",
  "current_speed": 200,
  "telemetry": {
    "dist": 42.6,
    "moist": 1840,
    "moist_pct": 68.5,
    "a1": 612,
    "a2": 705,
    "d1": 0,
    "d2": 1,
    "light_level": 0.78,
    "light_direction_error": -0.05,
    "ts": 172000000,
    "age_seconds": 0.04
  }
}
```

#### `POST /api/rover/sim/sun`
Updates virtual sun position in simulation mode.
- **Payload:** `{"x": 220.0, "y": 180.0, "enabled": true}`

#### `POST /api/rover/calibrate`
Sets calibration raw values for moisture probe.
- **Payload:** `{"dry_raw": 2800, "wet_raw": 1400}`

---

### 1.2 Autonomous Behavior & Mission Controls

#### `GET /api/behavior/status`
Returns world state, current behavior state, and active decision rationale.
- **Response Example:**
```json
{
  "state": "SEEK_SUN",
  "is_armed": true,
  "mission_active": true,
  "current_emotion": "excited",
  "last_action": "F",
  "reason": "Steering toward sun (lvl=0.74, err=+0.02)",
  "environment_mode": "auto",
  "water_mode": "AUTO",
  "is_day": true,
  "is_thirsty": false,
  "sun_satisfied": false,
  "sun_dwell_remaining_s": 5.0,
  "loneliness_s": 4.2
}
```

#### `POST /api/behavior/arm-mission`
Arms motors and activates autonomous mission cycle.
- **Response:** `{"ok": true, "mission_active": true, "is_armed": true}`

#### `POST /api/behavior/disarm-mission`
Stops autonomous mission cycle and disarms motors.
- **Response:** `{"ok": true, "mission_active": false, "is_armed": false}`

#### `POST /api/behavior/mode`
Sets manual environment or water overrides.
- **Payload:** `{"env_mode": "auto" | "force_on" | "force_off", "water_mode": "AUTO" | "FORCE_DRY" | "FORCE_WET"}`

#### `POST /api/behavior/trigger`
Dispatches manual behavior test triggers.
- **Payload:** `{"action": "force_beg" | "force_recover" | "reset_sun" | "monologue"}`

---

### 1.3 Face, Voice & System APIs

#### `POST /api/face/emotion`
Sets Sprout's vector face emotion.
- **Payload:** `{"emotion": "happy", "duration": 1.0}`

#### `POST /api/voice/speak`
Enqueues a line for speech synthesis and playback on the phone.
- **Payload:** `{"text": "Hello human!", "category": "conversation", "emotion": "happy"}`

#### `GET /api/camera/frame`
Returns current camera JPEG frame (`image/jpeg`).

#### `GET /api/system/stats`
Returns system CPU, memory, uptime, and worker states.

#### `GET /api/logs`
Returns recent ring-buffer logs with optional level filter (`?limit=100&level=INFO`).

---

## 2. WebSocket Protocols

### 2.1 Phone WebSocket (`/ws/phone`)
- **Binary Ingress (Client -> Server):**
  - Prefix `0x01` + JPEG bytes: Raw uncropped phone camera frame, portrait 9:16 target (720x1280 ideal); actual capture dimensions are reported by phone permission metadata.
  - Prefix `0x02` + Int16 PCM bytes: Mono audio (16,000 Hz).
- **JSON Messages (Server -> Client):**
  - `{"type": "speak", "id": "...", "text": "...", "audio_url": "...", "emotion": "...", "duration": 2.5}`
  - `{"type": "emotion", "emotion": "excited", "duration": 1.0}`
  - `{"type": "listening", "active": true | false}`
  - `{"type": "parameters", "parameters": {...}}`

### 2.2 Dashboard WebSocket (`/ws/dashboard`)
- **High-Frequency Telemetry Tick (Server -> Client):**
  Sent every 100ms with rover telemetry, behavior state, distance, moisture, and simulation coordinates.
- **Client Actions (Client -> Server):**
  `{"action": "move", "dir": "F"}`, `{"action": "speed", "speed": 220}`, `{"action": "estop"}`.
