"""Unit tests for SpeechManager prioritization, queuing, and lifecycle."""

import asyncio
import time
import pytest

from sprout.brain.speech_manager import SpeechManager, SpeechJob, PRIORITIES


def test_speech_manager_prioritization():
    async def _test():
        delivered = []

        async def mock_deliver(job: SpeechJob):
            delivered.append(job.text)

        async def mock_tts(text: str, speed: float, pitch: float):
            return f"/outputs/{text}.wav", 0.1

        mgr = SpeechManager(
            tts_synthesizer=mock_tts,
            phone_deliver_fn=mock_deliver,
            max_job_age_s=5.0
        )
        mgr.start()

        # Enqueue in reverse order of priority
        await mgr.enqueue("idle comment", category="idle")
        await mgr.enqueue("lonely thought", category="lonely")
        await mgr.enqueue("water begging", category="begging")
        await mgr.enqueue("user conversation", category="conversation")

        # Give small moment to process
        await asyncio.sleep(0.05)
        # Signal audio ended
        mgr.on_audio_ended(mgr._current_speech_id or "")

        mgr.stop()
        assert len(delivered) >= 1
        # The highest priority job (conversation) must be processed first!
        assert delivered[0] == "user conversation"

    asyncio.run(_test())


def test_priorities_ordering():
    assert PRIORITIES["conversation"] > PRIORITIES["begging"]
    assert PRIORITIES["begging"] > PRIORITIES["recovered"]
    assert PRIORITIES["recovered"] > PRIORITIES["judging"]
    assert PRIORITIES["judging"] > PRIORITIES["greeting"]
    assert PRIORITIES["greeting"] > PRIORITIES["lonely"]
    assert PRIORITIES["lonely"] > PRIORITIES["idle"]
