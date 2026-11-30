# SPROUT Typed Pipeline Contract

This document details the typed handover contract between perception, visual analysis, personality generation, and physical outputs.

---

## 1. Handover Schema (Vision -> Intelligence)

When an event triggers (person detected, plant discovered, bright light centroid found), the perception workers compile a structured `HandoverPayload`:

```python
class HandoverPayload(BaseModel):
    timestamp: float
    trigger_type: Literal["person", "plant", "light", "idle"]
    camera_resolution: tuple[int, int]  # (720, 1280), portrait 9:16 target
    
    # Cactus Mirage Detections
    subjects: list[DetectedSubject]
    
    # OpenCV Light Intelligence
    light_stats: LightStats
    
    # Rover Physical Telemetry
    sonar_distance_cm: float
    soil_moisture_pct: float
    
    # Event State
    cooldown_active: bool
    is_repeated_subject: bool
```

### 1.1 DetectedSubject
```python
class DetectedSubject(BaseModel):
    id: str
    label: str  # "person" or "plant"
    confidence: float  # 0.0 to 1.0
    bbox: list[float]  # [ymin, xmin, ymax, xmax] normalized 0.0 to 1.0
    center_x: float  # 0.0 (left) to 1.0 (right)
    area_ratio: float  # Subject area / frame area
```

### 1.2 LightStats
```python
class LightStats(BaseModel):
    brightest_centroid: tuple[float, float]  # (x, y) normalized
    peak_intensity: float  # 0.0 to 1.0
    direction_error: float  # -1.0 (left) to +1.0 (right)
    is_sun_candidate: bool
```

---

## 2. SmolVLM Observation Schema (VLM Output)

When SmolVLM analyzes a cropped candidate, it returns strictly structured JSON conforming to:

```json
{
  "subject_type": "person",
  "apparent_activity": "sitting and looking at laptop",
  "emotional_expression": "neutral or mildly curious",
  "plant_condition": {
    "is_plant": false,
    "leaf_health": "unknown",
    "wilting_score": 0.0
  },
  "visual_novelty_score": 0.85
}
```

---

## 3. LFM Personality Output Schema (LLM Output)

The LiquidAI LFM 2.5 1.2B personality engine generates dialogue using the compact schema:

```json
{
  "speech_text": "Hey human! Are you working on my code again? Don't break my wheels!",
  "emotion": "playful",
  "intensity": 0.8
}
```

The server expands this compact tuple using `config/emotion_map.yaml` to dynamically inject:
- `voice_speed`: Piper length scaling (e.g., 0.8 for playful, 0.6 for sleepy)
- `voice_pitch`: DSP pitch adjustment (+4.0 semitones for excited)
- `facial_parameters`: Numeric SVG rig offsets
