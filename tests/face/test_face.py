"""Unit tests for SPROUT Face Bridge and protocol validation."""

import pytest
import asyncio
from sprout.face.face_bridge import FaceBridge, CANONICAL_EMOTIONS, CANONICAL_PARAMETERS


def test_canonical_catalog():
    assert len(CANONICAL_EMOTIONS) == 25
    assert len(CANONICAL_PARAMETERS) == 18
    assert "idle" in CANONICAL_EMOTIONS
    assert "listening" in CANONICAL_EMOTIONS
    assert "speaking" in CANONICAL_EMOTIONS
    assert "judging" in CANONICAL_EMOTIONS
    assert "mouthOpenness" in CANONICAL_PARAMETERS


def test_face_bridge_emits_protocol_messages():
    async def _run():
        messages = []

        async def mock_broadcast(msg):
            messages.append(msg)

        bridge = FaceBridge(mock_broadcast)

        # 1. Emotion
        await bridge.set_emotion("smug", duration=1.2)
        assert messages[-1] == {"type": "emotion", "emotion": "smug", "duration": 1.2}

        # 2. Look
        await bridge.look_at(0.5, -0.3)
        assert messages[-1] == {"type": "look", "x": 0.5, "y": -0.3}

        # 3. Parameters
        await bridge.set_parameters({"eyeSize": 1.5, "mouthOpenness": 0.8})
        assert messages[-1] == {"type": "parameters", "parameters": {"eyeSize": 1.5, "mouthOpenness": 0.8}}

        # 4. Action
        await bridge.trigger_action("bounce")
        assert messages[-1] == {"type": "action", "action": "bounce"}

        # 5. Speech Start & End
        await bridge.speech_start("Hello world", intensity=0.9)
        assert messages[-1] == {"type": "speech_start", "text": "Hello world", "intensity": 0.9}
        assert bridge.is_speaking is True

        await bridge.speech_end()
        assert messages[-1] == {"type": "speech_end"}
        assert bridge.is_speaking is False

        # 6. Combined speak
        await bridge.send_speak("spk_01", "You potato", "/outputs/spk_01.wav", emotion="playful")
        assert messages[-1]["type"] == "speak"
        assert messages[-1]["id"] == "spk_01"
        assert messages[-1]["audio_url"] == "/outputs/spk_01.wav"

        # 7. Listening
        await bridge.set_listening(True)
        assert any(m.get("type") == "listening" and m.get("active") is True for m in messages)

    asyncio.run(_run())
