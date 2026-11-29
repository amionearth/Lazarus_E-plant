"""Unit tests for SPROUT acoustic and voice pipeline."""

import os
from pathlib import Path
import numpy as np
import pytest

from sprout.phone.audio_source import PhoneAudioSource, LaptopMicSource
from sprout.voice.dialog_manager import SproutDialogManager


def test_phone_audio_source_ingestion():
    source = PhoneAudioSource(sample_rate=16000)
    received_frames = []

    source.set_callback(lambda samples: received_frames.append(samples))
    source.start()
    assert source.is_active is True

    # Feed dummy 80ms chunk (1280 int16 samples)
    dummy_samples = (np.sin(np.linspace(0, 3.14 * 2, 1280)) * 10000).astype(np.int16)
    source.feed_pcm_bytes(dummy_samples.tobytes())

    assert len(received_frames) == 1
    assert len(received_frames[0]) == 1280
    assert received_frames[0].dtype == np.int16
    metrics = source.get_metrics()
    assert metrics["chunks"] == 1
    assert metrics["samples"] == 1280
    assert metrics["streaming"] is True

    source.stop()
    assert source.is_active is False


def test_phone_audio_source_tracks_stream_without_optional_consumer():
    source = PhoneAudioSource(sample_rate=16000)
    source.start()
    source.feed_pcm_bytes(np.full(1280, 1200, dtype=np.int16).tobytes())
    assert source.get_metrics()["chunks"] == 1
    assert source.get_metrics()["peak"] == 1200
    source.stop()


def test_dialog_manager_rule_fallback():
    dm = SproutDialogManager()
    
    # 1. Greeting
    resp = dm.generate_response("Hello Sprout")
    assert resp is not None
    assert len(resp) > 0

    # 2. Plant / Water query
    resp_water = dm.generate_response("Do you need water?")
    assert resp_water is not None

    # 3. Light query
    resp_light = dm.generate_response("Find some sunlight")
    assert resp_light is not None

    # 4. Unknown query returns playful fallback
    resp_unknown = dm.generate_response("Supercalifragilisticexpialidocious")
    assert resp_unknown is not None


def test_models_exist():
    repo_root = Path(__file__).resolve().parents[2]
    kiwi_onnx = repo_root / "models" / "kiwi.onnx"
    piper_onnx = repo_root / "models" / "en_US-lessac-medium.onnx"
    assert kiwi_onnx.exists(), "models/kiwi.onnx must be present"
    assert piper_onnx.exists(), "models/en_US-lessac-medium.onnx must be present"
