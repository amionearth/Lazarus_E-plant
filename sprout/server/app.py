"""SPROUT Unified FastAPI Server Application."""

from __future__ import annotations

import asyncio
import io
import json
import logging
import os
import platform
import time
from pathlib import Path
from typing import Any, Optional

import cv2
import numpy as np
import psutil
import qrcode
from fastapi import FastAPI, Request, Response, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from sprout.brain.behavior import BehaviorEngine
from sprout.brain.drives import DriveEvaluator
from sprout.brain.speech_manager import SpeechManager
from sprout.core.certs import detect_lan_ip, ensure_certificates
from sprout.core.config import SproutConfig
from sprout.core.logging import get_recent_logs, setup_logging
from sprout.core.paths import CERTS_DIR, OUTPUTS_DIR, RECORDINGS_DIR, REPO_ROOT, WEB_DIR
from sprout.face.face_bridge import FaceBridge
from sprout.rover.calibration import SensorCalibrator
from sprout.rover.esp_client import EspRoverClient
from sprout.rover.sim_rover import SimRover
from sprout.server.ws_phone import global_audio_source, global_frame_source
from sprout.voice.engines.tts.piper import PiperTTS
from sprout.voice.phone_pipeline import PhoneVoicePipeline

logger = logging.getLogger("sprout.server")


def create_app(sim_mode: bool = False, config_path: Optional[Path | str] = None) -> FastAPI:
    setup_logging()
    config = SproutConfig.load(config_path)
    app = FastAPI(title="SPROUT Autonomous Plant-Pet Rover Unified Server", version="0.1.0")

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Network Addressing
    lan_ip = detect_lan_ip()
    port = config.get("server", {}).get("port", 8443)
    server_url = f"https://{lan_ip}:{port}"
    phone_url = f"https://{lan_ip}:{port}/phone"

    # Core Subsystems
    face_bridge = FaceBridge()
    calibrator = SensorCalibrator(
        moisture_dry_raw=config.get("rover", {}).get("soil_dry_raw", 2800),
        moisture_wet_raw=config.get("rover", {}).get("soil_wet_raw", 1400),
    )

    if sim_mode:
        rover = SimRover(calibrator=calibrator)
    else:
        esp_host = config.get("rover", {}).get("ip", "sprout-rover.local")
        esp_url = config.get("rover", {}).get("base_url", f"http://{esp_host}")
        rover = EspRoverClient(base_url=esp_url, calibrator=calibrator)

    async def deliver_to_phone(job: Any) -> None:
        audio_url = f"/outputs/{Path(job.audio_path).name}" if getattr(job, "audio_path", None) else ""
        await face_bridge.send_speak(
            speech_id=getattr(job, "job_id", "s1"),
            text=getattr(job, "text", ""),
            audio_url=audio_url,
            emotion=getattr(job, "emotion", "happy"),
            intensity=getattr(job, "intensity", 0.7),
            duration=getattr(job, "duration_s", 2.5),
        )

    piper = PiperTTS(voice_path=str(REPO_ROOT / config.get("voice", {}).get("tts", {}).get(
        "voice_path", "models/en_US-lessac-medium.onnx"
    )))

    async def synthesize_speech(text: str, speed: float, pitch: float) -> tuple[str, float]:
        output = OUTPUTS_DIR / f"speech_{int(time.time() * 1000)}_{os.getpid()}.wav"
        result = await asyncio.to_thread(
            piper.generate,
            text,
            output,
            speed=speed,
            pitch=pitch,
            volume=config.get("voice", {}).get("tts", {}).get("volume", 1.0),
            kid_mode=config.get("voice", {}).get("tts", {}).get("kid_voice", True),
        )
        return str(output), float(result.get("audio_duration", 2.5))

    speech_manager = SpeechManager(tts_synthesizer=synthesize_speech, phone_deliver_fn=deliver_to_phone)
    drives = DriveEvaluator(
        sun_dwell_seconds=config.get("behavior", {}).get("sun_dwell_seconds", 5.0),
        lonely_after_seconds=config.get("behavior", {}).get("lonely_after_seconds", 30.0),
    )
    behavior_engine = BehaviorEngine(
        rover=rover,
        face_bridge=face_bridge,
        speech_manager=speech_manager,
        drives=drives,
    )

    # Static assets mounting
    phone_dir = WEB_DIR / "phone"
    dashboard_dir = WEB_DIR / "dashboard"
    trainer_dir = WEB_DIR / "trainer"

    if (phone_dir / "face").exists():
        app.mount("/face", StaticFiles(directory=str(phone_dir / "face")), name="face")
    if (dashboard_dir / "css").exists():
        app.mount("/css", StaticFiles(directory=str(dashboard_dir / "css")), name="css")
    if (dashboard_dir / "js").exists():
        app.mount("/js", StaticFiles(directory=str(dashboard_dir / "js")), name="js")
    if OUTPUTS_DIR.exists():
        app.mount("/outputs", StaticFiles(directory=str(OUTPUTS_DIR)), name="outputs")

    # Connected WebSockets
    dashboard_sockets: set[WebSocket] = set()
    phone_sockets: set[WebSocket] = set()
    phone_permissions: dict[str, Any] = {"camera": False, "mic": False, "audio": False, "width": 0, "height": 0}

    async def broadcast_to_phone(message: dict[str, Any]) -> None:
        for ws in tuple(phone_sockets):
            try:
                await ws.send_json(message)
            except Exception:
                phone_sockets.discard(ws)

    async def broadcast_to_dashboard(message: dict[str, Any]) -> None:
        for ws in tuple(dashboard_sockets):
            try:
                await ws.send_json(message)
            except Exception:
                dashboard_sockets.discard(ws)

    face_bridge.set_broadcaster(broadcast_to_phone)

    # QR Code generator
    def generate_qr_bytes(data: str) -> bytes:
        qr = qrcode.QRCode(box_size=8, border=2)
        qr.add_data(data)
        qr.make(fit=True)
        img = qr.make_image(fill_color="black", back_color="white")
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        return buf.getvalue()

    # Cached placeholder camera frame
    _placeholder_jpeg: Optional[bytes] = None

    def get_placeholder_frame() -> bytes:
        nonlocal _placeholder_jpeg
        if _placeholder_jpeg is None:
            canvas = np.zeros((720, 1280, 3), dtype=np.uint8)
            cv2.rectangle(canvas, (20, 20), (1260, 700), (25, 35, 28), -1)
            cv2.rectangle(canvas, (20, 20), (1260, 700), (45, 75, 50), 2)
            cv2.putText(canvas, "SPROUT CAMERA FEED", (380, 330), cv2.FONT_HERSHEY_SIMPLEX, 1.5, (155, 230, 169), 2)
            cv2.putText(canvas, f"Scan QR code or open {phone_url} on your phone", (300, 400), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (142, 160, 148), 2)
            _, encoded = cv2.imencode(".jpg", canvas, [int(cv2.IMWRITE_JPEG_QUALITY), 85])
            _placeholder_jpeg = encoded.tobytes()
        return _placeholder_jpeg

    # -----------------------------------------------------------------------
    # Lifespan background workers
    # -----------------------------------------------------------------------
    _bg_tasks: list[asyncio.Task] = []

    async def dashboard_telemetry_loop() -> None:
        while True:
            try:
                if dashboard_sockets:
                    world = behavior_engine.world
                    telem = rover.latest_telemetry
                    update = {
                        "type": "telemetry_tick",
                        "time": time.time(),
                        "sim_mode": sim_mode,
                        "state": world.behavior_state,
                        "emotion": world.current_emotion,
                        "reason": world.decision_reason,
                        "motor_action": world.last_motor_action,
                        "is_armed": rover.is_armed,
                        "is_estop": rover.is_estop,
                        "is_day": world.is_day,
                        "is_thirsty": world.is_thirsty,
                        "sun_satisfied": world.sun_satisfied,
                        "sun_dwell_remaining": round(world.sun_dwell_remaining_s, 1),
                        "loneliness_s": round(world.loneliness_timer_s, 1),
                        "distance_cm": telem.get("dist", -1.0),
                        "moisture_raw": telem.get("moist", 0),
                        "moisture_pct": round(telem.get("moist_pct", 50.0), 1),
                        "light_level": round(telem.get("light_level", 0.0), 3),
                        "light_error": round(telem.get("light_direction_error", 0.0), 3),
                        "connected_phones": len(phone_sockets),
                        "fps": round(global_frame_source.measured_fps, 1),
                        "dropped_frames": global_frame_source.dropped_count,
                        "phone_permissions": dict(phone_permissions),
                        "mic_metrics": global_audio_source.get_metrics(),
                        "recent_speech": world.dialogue_history[-5:] if world.dialogue_history else [],
                    }
                    if sim_mode and isinstance(rover, SimRover):
                        update["sim"] = {
                            "x": round(rover.x, 1),
                            "y": round(rover.y, 1),
                            "heading": round(rover.heading, 1),
                            "sun_x": round(rover.sun_x, 1),
                            "sun_y": round(rover.sun_y, 1),
                            "sun_enabled": rover.sun_enabled,
                            "obstacles": rover.obstacles,
                            "arena_w": rover.arena_width,
                            "arena_h": rover.arena_height,
                        }
                    await broadcast_to_dashboard(update)
                await asyncio.sleep(0.1)
            except asyncio.CancelledError:
                break
            except Exception as exc:
                logger.debug("Error in dashboard telemetry loop: %s", exc)
                await asyncio.sleep(0.2)

    @app.on_event("startup")
    async def on_startup() -> None:
        logger.info("Initializing SPROUT Server subsystems (sim_mode=%s)...", sim_mode)
        await rover.start()
        await behavior_engine.start()
        speech_manager.start()
        app.state.phone_voice_pipeline = PhoneVoicePipeline(
            global_audio_source, face_bridge, speech_manager, asyncio.get_running_loop()
        )
        app.state.phone_voice_pipeline.start()
        _bg_tasks.append(asyncio.create_task(dashboard_telemetry_loop()))

    @app.on_event("shutdown")
    async def on_shutdown() -> None:
        logger.info("Shutting down SPROUT Server subsystems...")
        for t in _bg_tasks:
            t.cancel()
        await behavior_engine.stop()
        await rover.stop()
        voice_pipeline = getattr(app.state, "phone_voice_pipeline", None)
        if voice_pipeline:
            voice_pipeline.stop()
        speech_manager.stop()

    # -----------------------------------------------------------------------
    # HTTP View Routes
    # -----------------------------------------------------------------------
    @app.get("/", response_class=HTMLResponse)
    async def get_dashboard() -> Response:
        dash_index = dashboard_dir / "index.html"
        if dash_index.exists():
            return FileResponse(dash_index)
        return HTMLResponse("<h1>SPROUT Mission Dashboard</h1><p>Dashboard template loading...</p>")

    @app.get("/phone", response_class=HTMLResponse)
    async def get_phone() -> Response:
        phone_index = phone_dir / "index.html"
        if phone_index.exists():
            return FileResponse(phone_index)
        return HTMLResponse("<h1>SPROUT Phone Face</h1><p>Phone interface loading...</p>")

    @app.get("/phone.js")
    @app.get("/phone/phone.js")
    async def get_phone_js() -> Response:
        phone_js = phone_dir / "phone.js"
        if phone_js.exists():
            return FileResponse(phone_js, media_type="application/javascript")
        return Response(content="// phone.js not found", media_type="application/javascript", status_code=404)

    @app.get("/phone/audio-worklet.js")
    async def get_phone_audio_worklet() -> Response:
        worklet_js = phone_dir / "audio-worklet.js"
        if worklet_js.exists():
            return FileResponse(worklet_js, media_type="application/javascript")
        return Response(content="// audio worklet not found", media_type="application/javascript", status_code=404)

    @app.get("/trainer", response_class=HTMLResponse)
    async def get_trainer() -> Response:
        trainer_index = trainer_dir / "index.html"
        if trainer_index.exists():
            return FileResponse(trainer_index)
        return HTMLResponse("<h1>SPROUT Wake-Word Trainer</h1>")

    # -----------------------------------------------------------------------
    # System & Network APIs
    # -----------------------------------------------------------------------
    @app.get("/api/status")
    async def api_status() -> dict[str, Any]:
        return {
            "status": "online",
            "sim_mode": sim_mode,
            "lan_ip": lan_ip,
            "port": port,
            "server_url": server_url,
            "phone_url": phone_url,
            "connected_phones": len(phone_sockets),
            "connected_dashboards": len(dashboard_sockets),
            "phone_permissions": dict(phone_permissions),
            "camera_metrics": global_frame_source.get_metrics(),
            "mic_metrics": global_audio_source.get_metrics(),
            "voice_pipeline": getattr(getattr(app.state, "phone_voice_pipeline", None), "get_status", lambda: {"running": False})(),
            "current_emotion": face_bridge.current_emotion,
            "is_speaking": face_bridge.is_speaking,
            "is_listening": face_bridge.is_listening,
            "current_caption": face_bridge.current_caption,
        }

    @app.get("/api/qr")
    async def api_qr() -> Response:
        img_bytes = generate_qr_bytes(phone_url)
        return Response(content=img_bytes, media_type="image/png")

    @app.get("/api/network-info")
    async def api_network_info() -> dict[str, Any]:
        return {
            "lan_ip": lan_ip,
            "server_url": server_url,
            "phone_url": phone_url,
        }

    @app.get("/api/system/stats")
    async def api_system_stats() -> dict[str, Any]:
        proc = psutil.Process(os.getpid())
        mem = psutil.virtual_memory()
        return {
            "cpu_percent": psutil.cpu_percent(),
            "process_cpu_percent": proc.cpu_percent(),
            "ram_used_mb": round(proc.memory_info().rss / 1024 / 1024, 1),
            "system_ram_percent": mem.percent,
            "platform": platform.platform(),
            "uptime_seconds": round(time.time() - proc.create_time(), 1),
            "workers": {
                "rover_connected": rover.connected,
                "behavior_running": behavior_engine._running,
                "camera_fps": round(global_frame_source.measured_fps, 1),
                "audio_active": global_audio_source.is_active,
                "audio_metrics": global_audio_source.get_metrics(),
            }
        }

    @app.get("/api/logs")
    async def api_logs(limit: int = 100, level: str = "ALL") -> dict[str, Any]:
        logs = get_recent_logs(limit=limit, level=level)
        return {"logs": logs}

    # -----------------------------------------------------------------------
    # Rover Control APIs
    # -----------------------------------------------------------------------
    @app.post("/api/rover/arm")
    async def api_rover_arm() -> dict[str, Any]:
        rover.arm()
        logger.info("Rover armed via API.")
        return {"ok": True, "is_armed": rover.is_armed}

    @app.post("/api/rover/disarm")
    async def api_rover_disarm() -> dict[str, Any]:
        rover.disarm()
        logger.info("Rover disarmed via API.")
        return {"ok": True, "is_armed": rover.is_armed}

    @app.post("/api/rover/estop")
    async def api_rover_estop() -> dict[str, Any]:
        rover.emergency_stop()
        behavior_engine.world.is_estop = True
        logger.warning("EMERGENCY STOP triggered via API.")
        return {"ok": True, "is_estop": rover.is_estop}

    @app.post("/api/rover/reset-estop")
    async def api_rover_reset_estop() -> dict[str, Any]:
        rover.reset_estop()
        behavior_engine.world.is_estop = False
        logger.info("Emergency stop reset via API.")
        return {"ok": True, "is_estop": rover.is_estop}

    @app.post("/api/rover/move")
    async def api_rover_move(request: Request) -> dict[str, Any]:
        data = await request.json()
        direction = data.get("dir", "S").upper()
        ok = await rover.move(direction)
        return {"ok": ok, "dir": direction}

    @app.post("/api/rover/speed")
    async def api_rover_speed(request: Request) -> dict[str, Any]:
        data = await request.json()
        speed = int(data.get("speed", 200))
        ok = await rover.set_speed(speed)
        return {"ok": ok, "speed": speed}

    @app.get("/api/rover/telemetry")
    async def api_rover_telemetry() -> dict[str, Any]:
        telem = rover.latest_telemetry
        res = {
            "is_armed": rover.is_armed,
            "is_estop": rover.is_estop,
            "current_direction": rover.current_direction,
            "current_speed": rover.current_speed,
            "telemetry": telem,
        }
        if sim_mode and isinstance(rover, SimRover):
            res["sim"] = {
                "x": rover.x,
                "y": rover.y,
                "heading": rover.heading,
                "sun_x": rover.sun_x,
                "sun_y": rover.sun_y,
                "sun_enabled": rover.sun_enabled,
                "obstacles": rover.obstacles,
            }
        return res

    @app.post("/api/rover/sim/sun")
    async def api_sim_sun(request: Request) -> dict[str, Any]:
        if not sim_mode or not isinstance(rover, SimRover):
            return {"ok": False, "error": "Not in simulation mode"}
        data = await request.json()
        x = float(data.get("x", rover.sun_x))
        y = float(data.get("y", rover.sun_y))
        enabled = bool(data.get("enabled", True))
        rover.set_sun_position(x, y, enabled=enabled)
        return {"ok": True, "sun_x": x, "sun_y": y, "enabled": enabled}

    @app.post("/api/rover/calibrate")
    async def api_calibrate(request: Request) -> dict[str, Any]:
        data = await request.json()
        dry = data.get("dry_raw")
        wet = data.get("wet_raw")
        if dry is not None:
            calibrator.set_moisture_dry(int(dry))
        if wet is not None:
            calibrator.set_moisture_wet(int(wet))
        return {"ok": True, "dry_raw": calibrator.moisture_dry_raw, "wet_raw": calibrator.moisture_wet_raw}

    # -----------------------------------------------------------------------
    # Behavior & Mission APIs
    # -----------------------------------------------------------------------
    @app.get("/api/behavior/status")
    async def api_behavior_status() -> dict[str, Any]:
        world = behavior_engine.world
        return {
            "state": world.behavior_state,
            "is_armed": world.is_armed,
            "mission_active": world.mission_active,
            "current_emotion": world.current_emotion,
            "last_action": world.last_motor_action,
            "reason": world.decision_reason,
            "environment_mode": world.environment_mode,
            "water_mode": world.water_mode,
            "is_day": world.is_day,
            "is_thirsty": world.is_thirsty,
            "sun_satisfied": world.sun_satisfied,
            "sun_dwell_remaining_s": world.sun_dwell_remaining_s,
            "loneliness_s": world.loneliness_timer_s,
            "recent_decisions": world.recent_decisions,
            "dialogue_history": world.dialogue_history,
        }

    @app.post("/api/behavior/arm-mission")
    async def api_arm_mission() -> dict[str, Any]:
        behavior_engine.arm_and_start_mission()
        return {"ok": True, "mission_active": True, "is_armed": True}

    @app.post("/api/behavior/disarm-mission")
    async def api_disarm_mission() -> dict[str, Any]:
        behavior_engine.stop_mission()
        return {"ok": True, "mission_active": False, "is_armed": False}

    @app.post("/api/behavior/mode")
    async def api_behavior_mode(request: Request) -> dict[str, Any]:
        data = await request.json()
        if "env_mode" in data:
            behavior_engine.world.environment_mode = data["env_mode"]
        if "water_mode" in data:
            behavior_engine.world.water_mode = data["water_mode"]
        return {
            "ok": True,
            "env_mode": behavior_engine.world.environment_mode,
            "water_mode": behavior_engine.world.water_mode,
        }

    @app.post("/api/behavior/trigger")
    async def api_behavior_trigger(request: Request) -> dict[str, Any]:
        data = await request.json()
        action = data.get("action")
        if action == "force_beg":
            behavior_engine.world.water_mode = "FORCE_DRY"
            await speech_manager.enqueue("Water me! My leaves are drying into crisps!", category="begging", emotion="begging")
        elif action == "force_recover":
            behavior_engine.world.water_mode = "FORCE_WET"
            await speech_manager.enqueue("Delicious! Thank you, human!", category="recovered", emotion="recovered")
        elif action == "reset_sun":
            behavior_engine.world.sun_satisfied = False
            behavior_engine.world.sun_dwell_remaining_s = 5.0
        elif action == "monologue":
            await speech_manager.enqueue("Did everyone abandon me? Am I just a lonely salad on wheels?", category="lonely", emotion="lonely")
        return {"ok": True, "action": action}

    # -----------------------------------------------------------------------
    # Face & Emotion APIs
    # -----------------------------------------------------------------------
    @app.post("/api/face/emotion")
    async def api_face_emotion(request: Request) -> dict[str, Any]:
        data = await request.json()
        emotion = data.get("emotion", "happy")
        duration = float(data.get("duration", 0.5))
        await face_bridge.set_emotion(emotion, duration=duration)
        behavior_engine.world.current_emotion = emotion
        return {"ok": True, "emotion": emotion}

    @app.post("/api/face/parameters")
    async def api_face_params(request: Request) -> dict[str, Any]:
        data = await request.json()
        params = data.get("params", {})
        await face_bridge.set_parameters(params)
        return {"ok": True, "params": params}

    @app.get("/api/face/status")
    async def api_face_status() -> dict[str, Any]:
        return {
            "current_emotion": face_bridge.current_emotion,
            "is_speaking": face_bridge.is_speaking,
            "is_listening": face_bridge.is_listening,
            "caption": face_bridge.current_caption,
        }

    # -----------------------------------------------------------------------
    # Voice APIs
    # -----------------------------------------------------------------------
    @app.post("/api/voice/speak")
    async def api_voice_speak(request: Request) -> dict[str, Any]:
        data = await request.json()
        text = data.get("text", "")
        category = data.get("category", "conversation")
        emotion = data.get("emotion", "happy")
        if not text.strip():
            return {"ok": False, "error": "Empty text"}
        job_id = await speech_manager.enqueue(text, category=category, emotion=emotion)
        return {"ok": True, "job_id": job_id, "text": text}

    @app.get("/api/voice/status")
    async def api_voice_status() -> dict[str, Any]:
        return {
            "is_speaking": speech_manager.is_speaking,
            "queue_size": len(speech_manager._queue),
            "recent_speech": behavior_engine.world.dialogue_history[-10:],
            "phone_pipeline": getattr(getattr(app.state, "phone_voice_pipeline", None), "get_status", lambda: {"running": False})(),
        }

    # -----------------------------------------------------------------------
    # Camera & Vision APIs
    # -----------------------------------------------------------------------
    @app.get("/api/camera/frame")
    async def api_camera_frame() -> Response:
        jpeg_bytes = global_frame_source.get_latest_jpeg()
        if jpeg_bytes is None:
            jpeg_bytes = get_placeholder_frame()
        return Response(content=jpeg_bytes, media_type="image/jpeg")

    @app.get("/api/vision/status")
    async def api_vision_status() -> dict[str, Any]:
        return {
            "camera_metrics": global_frame_source.get_metrics(),
            "humans_detected": behavior_engine.world.humans_detected,
            "plants_detected": behavior_engine.world.plants_detected,
            "light_stats": {
                "light_level": behavior_engine.world.light_level,
                "light_direction_error": behavior_engine.world.light_direction_error,
            }
        }

    # -----------------------------------------------------------------------
    # WebSockets
    # -----------------------------------------------------------------------
    @app.websocket("/ws/dashboard")
    async def ws_dashboard_handler(websocket: WebSocket) -> None:
        await websocket.accept()
        dashboard_sockets.add(websocket)
        logger.info("Dashboard client connected.")
        try:
            # Initial state
            await websocket.send_json({
                "type": "init",
                "sim_mode": sim_mode,
                "status": "online",
                "lan_ip": lan_ip,
                "phone_url": phone_url,
                "is_armed": rover.is_armed,
                "is_estop": rover.is_estop,
            })
            while True:
                msg_text = await websocket.receive_text()
                try:
                    payload = json.loads(msg_text)
                    action = payload.get("action")
                    if action == "move":
                        await rover.move(payload.get("dir", "S"))
                    elif action == "speed":
                        await rover.set_speed(int(payload.get("speed", 200)))
                    elif action == "estop":
                        rover.emergency_stop()
                        behavior_engine.world.is_estop = True
                    elif action == "arm":
                        rover.arm()
                    elif action == "disarm":
                        rover.disarm()
                    elif action == "emotion":
                        await face_bridge.set_emotion(payload.get("emotion", "happy"))
                except Exception as exc:
                    logger.debug("Error processing dashboard WS message: %s", exc)
        except WebSocketDisconnect:
            pass
        finally:
            dashboard_sockets.discard(websocket)
            logger.info("Dashboard client disconnected.")

    @app.websocket("/ws/phone")
    async def ws_phone_handler(websocket: WebSocket) -> None:
        nonlocal phone_permissions
        await websocket.accept()
        phone_sockets.add(websocket)
        logger.info("Phone client connected.")
        try:
            while True:
                msg = await websocket.receive()
                if msg.get("type") == "websocket.disconnect":
                    break
                if "bytes" in msg and msg["bytes"]:
                    payload = msg["bytes"]
                    prefix = payload[0]
                    if prefix == 0x01:
                        # JPEG camera frame
                        jpeg_bytes = payload[1:]
                        global_frame_source.feed_jpeg_bytes(jpeg_bytes)
                    elif prefix == 0x02:
                        # PCM Int16 mono audio
                        pcm_bytes = payload[1:]
                        global_audio_source.feed_pcm_bytes(pcm_bytes)
                elif "text" in msg and msg["text"]:
                    try:
                        text_data = json.loads(msg["text"])
                    except Exception:
                        continue
                    mtype = text_data.get("type")
                    if mtype == "client_ready":
                        face_bridge.handle_client_ready(text_data)
                    elif mtype == "client_state":
                        face_bridge.handle_client_state(text_data)
                    elif mtype == "permissions":
                        phone_permissions = {
                            "camera": bool(text_data.get("camera")),
                            "mic": bool(text_data.get("mic")),
                            "audio": bool(text_data.get("audio")),
                            "width": int(text_data.get("width") or 0),
                            "height": int(text_data.get("height") or 0),
                            "error": str(text_data.get("error", ""))[:240],
                        }
                        await broadcast_to_dashboard({"type": "phone_permissions", **phone_permissions})
                    elif mtype == "ping":
                        await websocket.send_json({"type": "pong", "t": text_data.get("t", 0)})
                    elif mtype == "audio_started":
                        face_bridge.is_speaking = True
                        await broadcast_to_dashboard({"type": "audio_started", "id": text_data.get("id")})
                    elif mtype == "audio_ended":
                        logger.info("Phone completed speech playback: %s", text_data.get("id"))
                        face_bridge.is_speaking = False
                        speech_manager.on_audio_ended(str(text_data.get("id", "")))
                        await broadcast_to_dashboard({"type": "audio_ended", "id": text_data.get("id")})
        except (WebSocketDisconnect, RuntimeError):
            pass
        finally:
            phone_sockets.discard(websocket)
            if not phone_sockets:
                phone_permissions = {"camera": False, "mic": False, "audio": False, "width": 0, "height": 0}
            logger.info("Phone client disconnected.")

    # State handles
    app.state.sim_mode = sim_mode
    app.state.rover = rover
    app.state.behavior_engine = behavior_engine
    app.state.speech_manager = speech_manager
    app.state.face_bridge = face_bridge
    app.state.calibrator = calibrator
    app.state.broadcast_to_dashboard = broadcast_to_dashboard
    app.state.broadcast_to_phone = broadcast_to_phone

    return app


def run_server(sim_mode: bool = False, host: str = "0.0.0.0", port: int = 8443) -> int:
    import uvicorn
    lan_ip = detect_lan_ip()
    cert_file, key_file = ensure_certificates(lan_ip)

    print("\n" + "=" * 60)
    print("  SPROUT AUTONOMOUS ROBOT SERVER")
    print("=" * 60)
    print(f"  Mode:            {'SIMULATION' if sim_mode else 'HARDWARE ROVER'}")
    print(f"  Laptop Dashboard: https://localhost:{port}/")
    print(f"  Phone Face:       https://{lan_ip}:{port}/phone")
    print(f"  LAN IP:           {lan_ip}")
    print(f"  Port:             {port}")
    print(f"  Certificates:     {cert_file.name}, {key_file.name}")
    print("=" * 60 + "\n")

    app = create_app(sim_mode=sim_mode)
    uvicorn.run(
        app,
        host=host,
        port=port,
        ssl_certfile=str(cert_file),
        ssl_keyfile=str(key_file),
        log_level="info",
    )
    return 0
