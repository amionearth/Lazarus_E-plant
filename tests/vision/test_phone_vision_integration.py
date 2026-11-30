"""Integration test for Phone camera frame ingestion and vision pipeline."""

import io
import time
import numpy as np
import pytest
from PIL import Image

from sprout.phone.frame_source import PhoneFrameSource
from sprout.vision.camera_receiver import CameraReceiver
from sprout.vision.light import LightIntelligence
from sprout.vision.common import load_config
from sprout.vision.llm import LineWriter


def test_phone_frame_source_to_camera_receiver():
    frame_source = PhoneFrameSource()

    # Generate synthetic 720x1280 9:16 portrait test frame
    img = Image.new("RGB", (720, 1280), color=(100, 150, 200))
    buf = io.BytesIO()
    img.save(buf, format="JPEG")
    jpeg_bytes = buf.getvalue()

    # Feed JPEG bytes
    frame_source.feed_jpeg_bytes(jpeg_bytes)
    assert frame_source.frame_count == 1
    assert frame_source.width == 720
    assert frame_source.height == 1280
    assert frame_source.get_metrics()["aspect_ratio"] == "720:1280"

    # Receiver retrieves frame
    rx = CameraReceiver(camera_source="test", width=1280, height=720)
    rgb = frame_source.pop_latest_rgb()
    assert rgb is not None
    assert rgb.shape == (1280, 720, 3)

    rx.push_frame(rgb)
    frame, ts, seq = rx.get_latest_frame()
    assert frame is not None
    assert frame.shape == (1280, 720, 3)
    assert rx.actual_width == 720
    assert rx.actual_height == 1280


def test_light_intelligence_processing():
    light = LightIntelligence(threshold=220, min_pixels=5, heatmap_alpha=0.40)

    # Test frame with bright spotlight on the right (x=950..1050, y=300..420)
    test_frame = np.zeros((720, 1280, 3), dtype=np.uint8)
    # Bright spot
    test_frame[300:420, 950:1050] = 255

    result = light.analyze(test_frame)
    assert len(result["light_sources"]) >= 1
    brightest_id = result["brightest_source"]
    assert brightest_id is not None
    brightest_source = next(s for s in result["light_sources"] if s["id"] == brightest_id)
    assert brightest_source["center_x"] > 0.5
    assert brightest_source["intensity"] > 0.8


def test_lfm_compact_emotion_integration():
    config = load_config()
    writer = LineWriter(config, mock=True, seed=42)

    # Handover payload
    handover = {
        "scene_summary": "A human in a room",
        "subjects": [
            {
                "id": "human_1",
                "type": "human",
                "visible_attributes": {"hair": "curly", "build": "average"},
                "roast_material": ["wearing mismatched socks"],
                "compliment_material": ["great smile"],
                "uncertainties": []
            }
        ]
    }

    result = writer.generate(trigger="human", vlm=handover, memory=[])
    assert "speech_text" in result
    assert "emotion" in result
    assert result["emotion"] in [
        "happy", "excited", "laughing", "sad", "crying", "angry", "scared", "surprised",
        "confused", "sleepy", "smug", "disgusted", "playful", "thinking", "begging",
        "idle", "listening", "speaking", "judging", "lonely", "dying", "recovered",
        "greeting", "sleeping", "love", "mischievous", "jealous", "dramatic", "neutral"
    ]
