"""SPROUT Face Bridge: Translates robot emotions and speech into face protocol messages."""

from __future__ import annotations

import logging
from typing import Any, Callable, Coroutine

logger = logging.getLogger("sprout.face")

# The 25 canonical emotion keys
CANONICAL_EMOTIONS = [
    # 15 Basic emotions
    "happy", "excited", "laughing", "sad", "crying", "angry", "scared", "surprised",
    "confused", "sleepy", "smug", "disgusted", "playful", "thinking", "begging",
    # 10 Robot operational states
    "idle", "listening", "speaking", "judging", "lonely", "dying", "recovered",
    "greeting", "sleeping", "love"
]

# The 18 canonical numeric parameters
CANONICAL_PARAMETERS = [
    "bodyScaleX", "bodyScaleY", "bodyOffsetY",
    "eyeSize", "eyeOpenness", "pupilOffsetX", "pupilOffsetY", "gazeDistance",
    "mouthOpenness", "mouthWidth", "mouthCurve", "mouthOffsetY",
    "blushOpacity",
    "leafLeftAngle", "leafRightAngle",
    "swaySpeed", "swayAmount", "speakingSpeed"
]


class FaceBridge:
    """Bridges high-level robot state to the 6-message face protocol."""

    def __init__(self, broadcast_fn: Callable[[dict[str, Any]], Coroutine[Any, Any, None]] | None = None) -> None:
        self.broadcast_fn = broadcast_fn
        self.current_emotion = "idle"
        self.is_speaking = False
        self.is_listening = False
        self.current_caption = ""
        self.client_specs: dict[str, Any] = {}
        self.client_state: dict[str, Any] = {}

    def set_broadcaster(self, fn: Callable[[dict[str, Any]], Coroutine[Any, Any, None]]) -> None:
        self.broadcast_fn = fn

    async def _send(self, msg: dict[str, Any]) -> None:
        if self.broadcast_fn:
            await self.broadcast_fn(msg)

    async def set_emotion(self, emotion: str, duration: float = 1.0) -> None:
        """Send emotion message."""
        if emotion not in CANONICAL_EMOTIONS:
            logger.warning("Unknown emotion %r, falling back to 'idle'", emotion)
            emotion = "idle"
        self.current_emotion = emotion
        await self._send({"type": "emotion", "emotion": emotion, "duration": duration})

    async def look_at(self, x: float, y: float) -> None:
        """Send look target direction (-1.0 to 1.0)."""
        await self._send({"type": "look", "x": max(-1.0, min(1.0, x)), "y": max(-1.0, min(1.0, y))})

    async def set_parameters(self, params: dict[str, float]) -> None:
        """Send numeric parameter updates."""
        await self._send({"type": "parameters", "parameters": params})

    async def trigger_action(self, action: str) -> None:
        """Trigger physical action: blink, bounce, wobble."""
        await self._send({"type": "action", "action": action})

    async def speech_start(self, text: str = "", intensity: float = 0.8) -> None:
        """Notify start of speech for mouth animation."""
        self.is_speaking = True
        self.current_caption = text
        await self._send({"type": "speech_start", "text": text, "intensity": intensity})

    async def speech_end(self) -> None:
        """Notify end of speech."""
        self.is_speaking = False
        await self._send({"type": "speech_end"})

    async def speak(self, text: str, emotion: str = "happy", duration: float = 2.5, audio_url: str = "") -> None:
        """Convenience method to deliver speech caption and animation."""
        import uuid
        await self.send_speak(str(uuid.uuid4())[:8], text, audio_url, emotion=emotion, duration=duration)

    async def send_speak(self, speech_id: str, text: str, audio_url: str, emotion: str = "smug",
                         intensity: float = 0.7, duration: float = 2.5) -> None:
        """Send combined speak command for phone audio playback, caption, and face sync."""
        self.is_speaking = True
        self.current_caption = text
        self.current_emotion = emotion
        await self._send({
            "type": "speak",
            "id": speech_id,
            "text": text,
            "audio_url": audio_url,
            "emotion": emotion,
            "intensity": intensity,
            "duration": duration,
        })

    async def set_listening(self, active: bool) -> None:
        """Notify phone whether the robot is actively recording speech after KIWI wake."""
        self.is_listening = active
        await self._send({"type": "listening", "active": active})
        if active:
            await self.set_emotion("listening", 0.5)

    def handle_client_ready(self, payload: dict[str, Any]) -> None:
        self.client_specs = payload.get("parameterSpecs", {})
        self.client_state = payload.get("state", {})
        logger.info("Face client connected: %d parameter specs registered.", len(self.client_specs))

    def handle_client_state(self, payload: dict[str, Any]) -> None:
        self.client_state = payload.get("state", {})
