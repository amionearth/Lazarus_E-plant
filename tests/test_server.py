"""Unit tests for SPROUT unified server endpoints and application skeleton."""

import pytest
from fastapi.testclient import TestClient

from sprout.server.app import create_app


def test_server_status_and_routes():
    app = create_app(sim_mode=True)
    with TestClient(app) as client:
        # 1. Status API
        resp = client.get("/api/status")
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "online"
        assert data["sim_mode"] is True
        assert "lan_ip" in data
        assert "phone_url" in data

        # 2. Network Info API
        resp = client.get("/api/network-info")
        assert resp.status_code == 200
        net_data = resp.json()
        assert "lan_ip" in net_data
        assert "server_url" in net_data

        # 3. QR API
        resp = client.get("/api/qr")
        assert resp.status_code == 200
        assert resp.headers["content-type"] == "image/png"
        assert len(resp.content) > 100

        # 4. Pages return 200
        assert client.get("/").status_code == 200
        assert client.get("/phone").status_code == 200
        assert client.get("/phone.js").status_code == 200
        assert "handleStart" in client.get("/phone.js").text
        assert client.get("/trainer").status_code == 200


def test_server_rover_control_endpoints():
    app = create_app(sim_mode=True)
    with TestClient(app) as client:
        # Arm / Disarm
        resp = client.post("/api/rover/arm")
        assert resp.status_code == 200
        assert resp.json()["is_armed"] is True

        resp = client.post("/api/rover/disarm")
        assert resp.status_code == 200
        assert resp.json()["is_armed"] is False

        # E-STOP
        resp = client.post("/api/rover/estop")
        assert resp.status_code == 200
        assert resp.json()["is_estop"] is True

        resp = client.post("/api/rover/reset-estop")
        assert resp.status_code == 200
        assert resp.json()["is_estop"] is False

        # Speed and Move
        resp = client.post("/api/rover/speed", json={"speed": 180})
        assert resp.status_code == 200
        assert resp.json()["speed"] == 180

        resp = client.post("/api/rover/move", json={"dir": "F"})
        assert resp.status_code == 200

        # Telemetry
        resp = client.get("/api/rover/telemetry")
        assert resp.status_code == 200
        telem = resp.json()
        assert "telemetry" in telem
        assert "sim" in telem

        # Calibrate
        resp = client.post("/api/rover/calibrate", json={"dry_raw": 2900, "wet_raw": 1350})
        assert resp.status_code == 200
        assert resp.json()["dry_raw"] == 2900

        # Sim Sun Lamp Drag
        resp = client.post("/api/rover/sim/sun", json={"x": 220.0, "y": 180.0, "enabled": True})
        assert resp.status_code == 200
        assert resp.json()["sun_x"] == 220.0


def test_server_behavior_and_mission_endpoints():
    app = create_app(sim_mode=True)
    with TestClient(app) as client:
        # Status
        resp = client.get("/api/behavior/status")
        assert resp.status_code == 200
        b_data = resp.json()
        assert "state" in b_data
        assert "environment_mode" in b_data

        # Arm & Start Mission
        resp = client.post("/api/behavior/arm-mission")
        assert resp.status_code == 200
        assert resp.json()["mission_active"] is True

        # Mode toggles
        resp = client.post("/api/behavior/mode", json={"env_mode": "force_on", "water_mode": "FORCE_DRY"})
        assert resp.status_code == 200
        assert resp.json()["env_mode"] == "force_on"

        # Behavior triggers
        resp = client.post("/api/behavior/trigger", json={"action": "reset_sun"})
        assert resp.status_code == 200
        assert resp.json()["action"] == "reset_sun"


def test_server_face_voice_camera_system_endpoints():
    app = create_app(sim_mode=True)
    with TestClient(app) as client:
        # Face Emotion
        resp = client.post("/api/face/emotion", json={"emotion": "excited", "duration": 0.8})
        assert resp.status_code == 200
        assert resp.json()["emotion"] == "excited"

        # Face Status
        resp = client.get("/api/face/status")
        assert resp.status_code == 200
        assert resp.json()["current_emotion"] == "excited"

        # Voice Speak
        resp = client.post("/api/voice/speak", json={"text": "Hello world from test suite!", "emotion": "happy"})
        assert resp.status_code == 200
        assert resp.json()["ok"] is True

        # Camera Frame (returns JPEG bytes)
        resp = client.get("/api/camera/frame")
        assert resp.status_code == 200
        assert resp.headers["content-type"] == "image/jpeg"
        assert len(resp.content) > 30
        assert resp.content.startswith(b"\xff\xd8")

        # System Stats
        resp = client.get("/api/system/stats")
        assert resp.status_code == 200
        assert "cpu_percent" in resp.json()
        assert "ram_used_mb" in resp.json()

        # Logs
        resp = client.get("/api/logs")
        assert resp.status_code == 200
        assert "logs" in resp.json()
