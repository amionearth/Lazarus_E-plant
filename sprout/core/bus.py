"""Asyncio Event Bus and Typed Events for SPROUT."""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from typing import Any, Callable, Coroutine, Type, TypeVar

logger = logging.getLogger("sprout.bus")


# ---------------------------------------------------------------------------
# Typed Internal Events
# ---------------------------------------------------------------------------
@dataclass
class Event:
    timestamp: float = field(default_factory=lambda: asyncio.get_event_loop().time())


@dataclass
class FrameReceived(Event):
    frame_bytes: bytes = b""
    width: int = 1280
    height: int = 720
    source: str = "phone"


@dataclass
class Detections(Event):
    humans: list[dict[str, Any]] = field(default_factory=list)
    plants: list[dict[str, Any]] = field(default_factory=list)
    scene: dict[str, Any] = field(default_factory=dict)
    latency_ms: float = 0.0


@dataclass
class LightMap(Event):
    brightest_x: float = 0.5        # 0.0 left, 1.0 right
    brightest_y: float = 0.5
    intensity: float = 0.0          # 0.0 to 1.0
    sources_count: int = 0
    overlay_jpeg: bytes | None = None


@dataclass
class SubjectStable(Event):
    subject_id: str = ""
    subject_type: str = "human"     # human or plant
    bbox: list[float] = field(default_factory=lambda: [0, 0, 1, 1])
    frame_bytes: bytes = b""


@dataclass
class VlmResult(Event):
    subject_id: str = ""
    scene_summary: str = ""
    observations: dict[str, Any] = field(default_factory=dict)
    confidence: float = 1.0


@dataclass
class LineReady(Event):
    speech_text: str = ""
    emotion: str = "smug"
    intensity: float = 0.7
    audio_path: str = ""
    duration_s: float = 0.0


@dataclass
class SpeakStarted(Event):
    speech_id: str = ""
    text: str = ""
    emotion: str = "smug"


@dataclass
class SpeakEnded(Event):
    speech_id: str = ""


@dataclass
class WakeDetected(Event):
    score: float = 0.0
    model: str = "KIWI"


@dataclass
class SttResult(Event):
    text: str = ""
    confidence: float = 1.0
    latency_ms: float = 0.0


@dataclass
class RoverSensors(Event):
    distance_cm: float = -1.0
    moisture_raw: int = 0
    moisture_pct: float = 0.0
    ldr_a1: int = 0
    ldr_a2: int = 0
    ldr_d1: int = 0
    ldr_d2: int = 0
    light_level: float = 0.0
    light_direction_error: float = 0.0 # -1.0 left, 0.0 center, +1.0 right
    is_stale: bool = False


@dataclass
class WaterState(Event):
    water_low: bool = False
    is_thirsty: bool = False
    moisture_pct: float = 50.0


@dataclass
class SunState(Event):
    sun_available: bool = False
    sun_satisfied: bool = False
    dwell_remaining_s: float = 0.0


@dataclass
class BehaviorState(Event):
    state: str = "BOOT"
    armed: bool = False
    target: str = "none"
    last_action: str = "none"
    reason: str = ""


@dataclass
class Fault(Event):
    source: str = ""
    message: str = ""
    is_fatal: bool = False


# ---------------------------------------------------------------------------
# Event Bus Implementation
# ---------------------------------------------------------------------------
E = TypeVar("E", bound=Event)
EventHandler = Callable[[E], Coroutine[Any, Any, None]]


class EventBus:
    def __init__(self) -> None:
        self._subscribers: dict[Type[Event], list[EventHandler]] = {}
        self._lock = asyncio.Lock()

    def subscribe(self, event_type: Type[E], handler: EventHandler[E]) -> None:
        if event_type not in self._subscribers:
            self._subscribers[event_type] = []
        self._subscribers[event_type].append(handler)  # type: ignore

    async def publish(self, event: Event) -> None:
        handlers = self._subscribers.get(type(event), [])
        if not handlers:
            return
        tasks = []
        for h in handlers:
            try:
                tasks.append(asyncio.create_task(h(event)))
            except Exception as exc:
                logger.error("Error creating task for %s handler: %s", type(event).__name__, exc)
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)


# Global singleton event bus
bus = EventBus()
