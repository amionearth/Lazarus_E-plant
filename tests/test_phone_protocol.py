"""Unit tests for Phone WebSocket communication protocol."""

import json
import pytest
from fastapi.testclient import TestClient

from sprout.server.app import create_app
from sprout.server.ws_phone import global_audio_source, global_frame_source


def test_phone_websocket_handshake_and_frames():
    app = create_app(sim_mode=True)
    client = TestClient(app)
    global_audio_source.start()

    with client.websocket_connect("/ws/phone") as ws:
        # 1. Phone sends hello
        ws.send_text(json.dumps({
            "type": "hello",
            "ua": "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X)",
            "screen": "393x852"
        }))
        ws.send_text(json.dumps({
            "type": "permissions", "camera": True, "mic": True, "audio": True,
            "width": 720, "height": 1280
        }))

        # 2. Phone sends ping -> expects pong
        ws.send_text(json.dumps({"type": "ping", "t": 123456}))
        resp = ws.receive_json()
        assert resp["type"] == "pong"
        assert resp["t"] == 123456

        # 3. Binary 0x01 camera frame
        dummy_jpeg = b"\xff\xd8\xff\xe0" + b"\x00" * 32 + b"\xff\xd9"
        camera_payload = b"\x01" + dummy_jpeg
        ws.send_bytes(camera_payload)
        assert global_frame_source.frame_count >= 1

        # 4. Binary 0x02 PCM audio frame
        dummy_pcm = b"\x00\x00" * 1280
        audio_payload = b"\x02" + dummy_pcm
        ws.send_bytes(audio_payload)
        assert global_audio_source.get_metrics()["chunks"] >= 1

        # 5. Audio ended notification
        ws.send_text(json.dumps({"type": "audio_ended", "id": "speech_101"}))
        status = client.get("/api/status").json()
        assert status["phone_permissions"]["camera"] is True
        assert status["phone_permissions"]["mic"] is True
        assert status["phone_permissions"]["width"] == 720
        assert status["phone_permissions"]["height"] == 1280
    global_audio_source.stop()


def test_phone_page_loads_original_face_integration_and_audio_worklet():
    client = TestClient(create_app(sim_mode=True))
    page = client.get("/phone")
    assert page.status_code == 200
    assert "/face/integration.js" in page.text
    assert 'src="/phone/audio-worklet.js"' not in page.text
    assert "sprout-svg" in page.text
    assert "dev-panel" not in page.text

    phone_js = client.get("/phone.js").text
    assert "getUserMedia({" in phone_js
    assert 'aspectRatio: { ideal: 9 / 16 }' in phone_js
    assert 'width: { ideal: 720 }' in phone_js
    assert 'height: { ideal: 1280 }' in phone_js
    assert 'addEventListener("touchend"' in phone_js
    assert "window.Sprout?.poke()" in phone_js

    worklet = client.get("/phone/audio-worklet.js")
    assert worklet.status_code == 200
    assert "registerProcessor(\"sprout-pcm-capture\"" in worklet.text
