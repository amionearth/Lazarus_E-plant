"""Phone WebSocket frame and audio ingress handlers."""

from __future__ import annotations

import logging
from typing import Optional

from sprout.phone.audio_source import PhoneAudioSource
from sprout.phone.frame_source import PhoneFrameSource

logger = logging.getLogger("sprout.ws_phone")

# Global phone frame source and audio source
global_frame_source = PhoneFrameSource()
global_audio_source = PhoneAudioSource()


def handle_phone_frame(jpeg_bytes: bytes) -> None:
    global_frame_source.feed_jpeg_bytes(jpeg_bytes)


def handle_phone_audio(pcm_bytes: bytes) -> None:
    global_audio_source.feed_pcm_bytes(pcm_bytes)
