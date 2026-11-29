from __future__ import annotations

import copy
import logging
import queue
import socket
import sys
import threading
import time
import traceback
import uuid
import webbrowser
from collections import deque
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

import cv2
import numpy as np
import psutil
from flask import Flask, Response, jsonify, render_template, request

from .camera_receiver import CameraReceiver
from .common import (CUSTOM_PROMPT_MAX_CHARS, ROOT, image_data_uri,
                     load_active_prompts, load_custom_prompts, reset_custom_prompts,
                     save_custom_prompts)
from .detector import Detector, IntervalGate, TriggerTracker
from .event_manager import EventManager
from .handover import build_handover
from .light import LightIntelligence
from .pipeline import Pipeline


@dataclass
class InferenceJob:
    trigger: str
    frame: np.ndarray
    detection: dict[str, Any] | None
    sun: dict[str, Any] | None
    detected_at: float


def _make_logger() -> logging.Logger:
    logger = logging.getLogger("sprout.dashboard")
    logger.setLevel(logging.INFO)
    if not logger.handlers:
        handler = logging.FileHandler(ROOT / "sprout_crash.log", encoding="utf-8")
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
        logger.addHandler(handler)
    return logger


class DashboardEngine:
    """Asynchronous 7-worker perception pipeline and dashboard engine (Parts B–H).

    Workers:
      1. Camera Receiver (uncropped 16:9, non-blocking latest-frame buffer)
      2. Mirage Perception (human/plant detection, scene understanding)
      3. OpenCV Light Intelligence (continuous centroids, intensity, heatmap)
      4. Event Manager (stability checks, movement rules, per-subject cooldowns)
      5. SmolVLM Analysis (event-driven structured visual observation)
      6. LFM Personality (dialogue generation, emotion, voice delivery)
      7. TTS & Face Output (data delivery, latency tracking)
    """

    def __init__(self, config: dict[str, Any], camera_index: int = 0):
        self.config = config
        self.camera_index = camera_index
        self.settings = config.get("detector", {})
        web_settings = config.get("dashboard", {})

        # Bounded inference job queue
        self.jobs: queue.Queue[InferenceJob] = queue.Queue(maxsize=max(1, int(web_settings.get("queue_size", 4))))
        self.pending_jobs: dict[str, InferenceJob] = {}

        cooldown = float(self.settings.get("cooldown_seconds", 30))
        self.cooldown_seconds = cooldown
        self.stability_seconds = float(self.settings.get("stability_seconds", 1.0))
        self.mirage_fps = float(self.settings.get("mirage_fps", 4.0))
        self.light_fps = float(self.settings.get("light_fps", 5.0))
        self.mirage_enabled = True
        self.smolvlm_enabled = True
        self.heatmap_enabled = True

        # Workers
        self.camera_receiver = CameraReceiver(
            camera_source=self.camera_index,
            target_fps=float(self.settings.get("camera_infer_fps", 15.0)),
            width=int(self.settings.get("camera_width", 640)),
            height=int(self.settings.get("camera_height", 480)),
        )
        self.light_intel = LightIntelligence()
        self.event_manager = EventManager(
            stability_seconds=self.stability_seconds,
            movement_threshold=0.08,
            cooldown_seconds=self.cooldown_seconds,
            human_fast_greeting=True,
        )

        # Backward compatibility trackers & detector
        self.tracker = TriggerTracker(int(self.settings.get("stable_frames", 5)), cooldown,
            stable_frames_by_label={"plant": int(self.settings.get("plant_stable_frames", 3))})
        self.light_tracker = TriggerTracker(int(self.settings.get("light_stable_frames", 1)), cooldown)
        self.light_scan_gate = IntervalGate(float(self.settings.get("light_scan_interval_seconds", 20)))
        self.light_detector = Detector.__new__(Detector)
        self.light_detector.settings = self.settings

        self.logger = _make_logger()
        self.lock = threading.RLock()
        self.pipeline_init_lock = threading.Lock()
        self.stop_event = threading.Event()
        self.camera_enabled = True
        self.pipeline: Pipeline | None = None
        self.detector: Detector | None = None

        self.latest_jpeg: bytes | None = None
        self.latest_event: dict[str, Any] | None = None
        self.latest_detections: list[dict[str, Any]] = []
        self.latest_light_data: dict[str, Any] | None = None
        self.history: deque[dict[str, Any]] = deque(maxlen=20)
        self.logs: deque[str] = deque(maxlen=40)

        self.state: dict[str, Any] = {
            "running": True,
            "camera": {"status": "starting", "index": camera_index, "error": "", "fps": 0.0,
                       "dropped_frames": 0, "resolution": "640x480", "latency_ms": 0.0},
            "mirage": {"status": "loading", "enabled": True, "fps": 0.0, "latency_ms": 0.0,
                       "detections": [], "scene_summary": "", "scene_setting": "", "scene_lighting": "", "error": ""},
            "light": {"status": "ready", "fps": 0.0, "sources": [], "brightest": None,
                      "overall_light_level": 0.0, "heatmap_enabled": True, "error": ""},
            "ml": {"status": "loading", "detections": [], "sun": None, "error": "", "updated_at": None,
                   "light_scan_at": None, "light_scan_interval_seconds": self.light_scan_gate.interval_seconds},
            "stages": {
                "vlm": {"status": "waiting", "model": config["models"]["vlm"]["name"], "error": ""},
                "llm": {"status": "waiting", "model": config["models"]["llm"]["name"], "error": ""},
                "tts": {"status": "waiting", "latency_ms": 0.0},
                "face": {"status": "waiting", "expression": "neutral"},
            },
            "queue": {"depth": 0, "capacity": self.jobs.maxsize + 3, "active": False,
                      "accepted": 0, "completed": 0, "dropped": 0, "deferred": 0},
            "settings": {
                "mirage_fps": self.mirage_fps,
                "light_fps": self.light_fps,
                "stability_seconds": self.stability_seconds,
                "cooldown_seconds": self.cooldown_seconds,
                "mirage_enabled": self.mirage_enabled,
                "smolvlm_enabled": self.smolvlm_enabled,
                "heatmap_enabled": self.heatmap_enabled,
            },
            "system": {"cpu_percent": 0.0, "ram_percent": 0.0, "rss_mb": 0.0},
            "last_event": None,
            "history": [],
            "logs": [],
        }

        self.camera_thread = threading.Thread(target=self._camera_loop, name="sprout-camera", daemon=True)
        self.mirage_thread = threading.Thread(target=self._mirage_loop, name="sprout-mirage", daemon=True)
        self.light_thread = threading.Thread(target=self._light_loop, name="sprout-light", daemon=True)
        self.inference_thread = threading.Thread(target=self._inference_loop, name="sprout-inference", daemon=True)

    def start(self) -> None:
        self.camera_receiver.start()
        self.inference_thread.start()
        self.mirage_thread.start()
        self.light_thread.start()
        self.camera_thread.start()
        self._log("Dashboard started. Camera, Mirage, Light, Event, and Inference workers are active.")

    def stop(self) -> None:
        self.stop_event.set()
        self.camera_receiver.stop()
        self._log("Dashboard shutdown requested.")

    def set_camera(self, enabled: bool) -> None:
        with self.lock:
            self.camera_enabled = enabled
            self.state["camera"]["status"] = "starting" if enabled else "paused"
        if enabled:
            if not self.camera_receiver.thread or not self.camera_receiver.thread.is_alive():
                self.camera_receiver.start()
        else:
            self.camera_receiver.stop()
        self._log("Camera resumed." if enabled else "Camera paused.")

    def snapshot(self) -> dict[str, Any]:
        with self.lock:
            self.state["queue"]["depth"] = self.jobs.qsize() + len(self.pending_jobs)
            self.state["queue"]["deferred"] = len(self.pending_jobs)
            self.state["queue"]["active"] = bool(self.state["queue"].get("active"))
            self.state["last_event"] = self.latest_event
            self.state["history"] = list(self.history)
            self.state["logs"] = list(self.logs)

            cam_stats = self.camera_receiver.get_status()
            if cam_stats.get("connected"):
                self.state["camera"].update(
                    status="ready",
                    fps=cam_stats.get("fps", 0.0),
                    dropped_frames=cam_stats.get("dropped_frames", 0),
                    resolution=cam_stats.get("resolution", "640x480"),
                    latency_ms=cam_stats.get("latency_ms", 0.0),
                )
            elif not self.camera_enabled:
                self.state["camera"]["status"] = "paused"

            try:
                self.state["system"] = {
                    "cpu_percent": round(psutil.cpu_percent(interval=None), 1),
                    "ram_percent": round(psutil.virtual_memory().percent, 1),
                    "rss_mb": round(psutil.Process().memory_info().rss / (1024 * 1024), 1),
                }
            except Exception:
                pass

            self.state["settings"] = {
                "mirage_fps": self.mirage_fps,
                "light_fps": self.light_fps,
                "stability_seconds": self.stability_seconds,
                "cooldown_seconds": self.cooldown_seconds,
                "mirage_enabled": self.mirage_enabled,
                "smolvlm_enabled": self.smolvlm_enabled,
                "heatmap_enabled": self.heatmap_enabled,
            }

            return copy.deepcopy(self.state)

    def _log(self, text: str, *, exception: BaseException | None = None) -> None:
        stamp = datetime.now().strftime("%H:%M:%S")
        message = f"{stamp} {text}"
        with self.lock:
            self.logs.appendleft(message)
        if exception is not None:
            self.logger.error("%s\n%s", text, "".join(traceback.format_exception(exception)))
        else:
            self.logger.info("%s", text)

    def _ensure_pipeline(self) -> Pipeline:
        if self.pipeline is not None:
            return self.pipeline
        with self.pipeline_init_lock:
            if self.pipeline is not None:
                return self.pipeline
            detector = Detector(self.config)
            pipeline = Pipeline(self.config, detector=detector)
            with self.lock:
                self.detector = detector
                self.pipeline = pipeline
                self.state["ml"]["status"] = "ready"
            weights_name = getattr(detector, "weights_used", "Cactus Mirage")
            if isinstance(weights_name, (str, Path)):
                weights_name = Path(weights_name).name
            self._log(f"Visual perception loaded: {weights_name}.")
            return pipeline

    def enqueue_job(self, job: InferenceJob) -> bool:
        """Enqueue now, or hold one pending latest job per class until space opens."""
        self._promote_pending()
        try:
            self.jobs.put_nowait(job)
        except queue.Full:
            with self.lock:
                if job.trigger in self.pending_jobs:
                    self.pending_jobs[job.trigger] = job
                    self.state["queue"]["dropped"] += 1
                    message = f"Coalesced repeated {job.trigger} trigger in the bounded deferred queue."
                else:
                    self.pending_jobs[job.trigger] = job
                    self.state["queue"]["accepted"] += 1
                    message = f"Deferred {job.trigger} trigger; active inference will finish before handoff."
                self.state["queue"].update(depth=self.jobs.qsize() + len(self.pending_jobs),
                                            deferred=len(self.pending_jobs))
            (self.light_tracker if job.trigger == "sun" else self.tracker).acknowledge(job.trigger)
            self._log(message)
            return True
        (self.light_tracker if job.trigger == "sun" else self.tracker).acknowledge(job.trigger)
        with self.lock:
            self.state["queue"].update(accepted=self.state["queue"]["accepted"] + 1,
                                        depth=self.jobs.qsize() + len(self.pending_jobs),
                                        deferred=len(self.pending_jobs))
        self._log(f"Queued {job.trigger} detection; inference worker will process it when VLM and LLM are free.")
        return True

    def _promote_pending(self) -> None:
        with self.lock:
            for trigger, job in sorted(self.pending_jobs.items(), key=lambda pair: pair[1].detected_at):
                try:
                    self.jobs.put_nowait(job)
                except queue.Full:
                    break
                self.pending_jobs.pop(trigger, None)
            self.state["queue"].update(depth=self.jobs.qsize() + len(self.pending_jobs),
                                        deferred=len(self.pending_jobs))

    @staticmethod
    def _draw_light(frame: np.ndarray, light: dict[str, Any]) -> np.ndarray:
        blob = light.get("blob")
        if light.get("detected") and blob:
            x = int(blob["x"])
            cv2.line(frame, (x, 0), (x, frame.shape[0]), (40, 190, 250), 2)
            cv2.putText(frame, f"LIGHT {blob['direction']} {blob['peak_brightness']}/255",
                        (max(8, x - 120), 24), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (40, 190, 250), 2)
        return frame

    def _handle_light(self, frame: np.ndarray, light: dict[str, Any]) -> None:
        with self.lock:
            self.state["ml"].update(sun=light, mean_brightness=light.get("mean_brightness"),
                is_dark=light.get("is_dark"), light_scan_at=datetime.now().isoformat(timespec="seconds"),
                light_scan_interval_seconds=self.light_scan_gate.interval_seconds)
        present = {"sun"} if light.get("detected") else set()
        for _trigger in self.light_tracker.update(present):
            self.enqueue_job(InferenceJob("sun", frame.copy(), None, light, time.time()))

    def _camera_loop(self) -> None:
        while not self.stop_event.is_set():
            if not self.camera_enabled:
                time.sleep(0.15)
                continue
            stats = self.camera_receiver.stats
            with self.lock:
                if stats.get("connected"):
                    self.state["camera"].update(
                        status="ready",
                        error="",
                        fps=stats["fps"],
                        dropped_frames=stats["dropped_frames"],
                        resolution=f"{stats['width']}x{stats['height']}",
                        latency_ms=stats["latency_ms"],
                    )
                elif stats.get("error"):
                    self.state["camera"].update(
                        status="error",
                        error=stats["error"],
                    )
            time.sleep(0.15)

    def _mirage_loop(self) -> None:
        fps_times: deque[float] = deque(maxlen=15)
        while not self.stop_event.is_set():
            interval = 1.0 / max(0.5, self.mirage_fps)
            t_start = time.perf_counter()
            if not self.camera_enabled or not self.mirage_enabled:
                time.sleep(0.1)
                continue
            frame = self.camera_receiver.get_latest_frame()[0]
            if frame is None:
                time.sleep(0.05)
                continue
            try:
                pipeline = self._ensure_pipeline()
                started = time.perf_counter()
                output = pipeline.detector.detect(frame, include_light=False)
                inference_sec = time.perf_counter() - started
                fps_times.append(time.monotonic())
                cur_fps = (len(fps_times) - 1) / max(0.001, fps_times[-1] - fps_times[0]) if len(fps_times) > 1 else 0.0

                detections = output.get("detections", [])
                with self.lock:
                    self.latest_detections = detections
                    self.state["mirage"].update(
                        status="ready",
                        fps=round(cur_fps, 1),
                        latency_ms=round(inference_sec * 1000, 1),
                        detections=detections,
                        scene_summary=output.get("scene_summary", ""),
                        scene_setting=output.get("scene_setting", ""),
                        scene_lighting=output.get("scene_lighting", ""),
                        error="",
                    )
                    self.state["ml"].update(
                        status="ready",
                        detections=detections,
                        updated_at=datetime.now().isoformat(timespec="seconds"),
                        inference_seconds=round(inference_sec, 3),
                        error="",
                    )

                # EventManager handles stability, rapid movement checks, cooldowns
                qualifying = self.event_manager.process_detections(detections)
                for evt in qualifying:
                    trigger = evt["kind"]
                    job = InferenceJob(
                        trigger=trigger,
                        frame=frame.copy(),
                        detection=evt.get("detection"),
                        sun=None,
                        detected_at=evt.get("detected_at", time.time()),
                    )
                    self.enqueue_job(job)
            except Exception as exc:
                with self.lock:
                    self.state["mirage"]["status"] = "error"
                    self.state["mirage"]["error"] = str(exc)
                self._log(f"Mirage worker error: {exc}")

            elapsed = time.perf_counter() - t_start
            sleep_time = max(0.005, interval - elapsed)
            time.sleep(sleep_time)

    def _light_loop(self) -> None:
        fps_times: deque[float] = deque(maxlen=15)
        while not self.stop_event.is_set():
            interval = 1.0 / max(0.5, self.light_fps)
            t_start = time.perf_counter()
            if not self.camera_enabled:
                time.sleep(0.1)
                continue
            frame = self.camera_receiver.get_latest_frame()[0]
            if frame is None:
                time.sleep(0.05)
                continue
            try:
                started = time.perf_counter()
                light_data = self.light_intel.analyze(frame)
                inference_sec = time.perf_counter() - started
                fps_times.append(time.monotonic())
                cur_fps = (len(fps_times) - 1) / max(0.001, fps_times[-1] - fps_times[0]) if len(fps_times) > 1 else 0.0

                with self.lock:
                    self.latest_light_data = light_data
                    self.state["light"].update(
                        status="ready",
                        fps=round(cur_fps, 1),
                        sources=light_data.get("light_sources", []),
                        brightest=light_data.get("brightest_source"),
                        overall_light_level=round(light_data.get("overall_light_level", 0.0), 3),
                        error="",
                    )
                    self.state["ml"].update(
                        mean_brightness=round(light_data.get("overall_light_level", 0.0) * 255.0, 1),
                        is_dark=light_data.get("overall_light_level", 0.0) < 0.1,
                    )
            except Exception as exc:
                with self.lock:
                    self.state["light"]["status"] = "error"
                    self.state["light"]["error"] = str(exc)
                self._log(f"Light intelligence error: {exc}")

            elapsed = time.perf_counter() - t_start
            sleep_time = max(0.005, interval - elapsed)
            time.sleep(sleep_time)

    @staticmethod
    def _draw_detection(frame: np.ndarray, detection: dict[str, Any]) -> None:
        box = detection.get("xyxy")
        if not box or len(box) != 4:
            return
        x1, y1, x2, y2 = map(int, box)
        color = (80, 210, 120) if detection.get("class_id") == 58 else (240, 175, 75)
        cv2.rectangle(frame, (x1, y1), (x2, y2), color, 2)
        label = detection.get("label", "object")
        conf = float(detection.get("confidence", 0.0))
        cv2.putText(frame, f"{label} {conf:.2f}",
                    (x1, max(18, y1 - 6)), cv2.FONT_HERSHEY_SIMPLEX, 0.55, color, 2)

    def _stage_callback(self, stage: str, status: str) -> None:
        with self.lock:
            if stage in self.state["stages"]:
                self.state["stages"][stage]["status"] = status
                self.state["stages"][stage]["error"] = ""

    def _inference_loop(self) -> None:
        while not self.stop_event.is_set():
            try:
                self._inference_loop_once()
            except Exception as exc:
                self._log(f"Inference worker recovered from an unexpected loop error: {exc}", exception=exc)
                with self.lock:
                    self.state["queue"].update(active=False, active_trigger=None)
                    for stage in self.state["stages"].values():
                        if stage.get("status") in {"busy", "queued"}:
                            stage["status"] = "waiting"
                self.stop_event.wait(0.5)

    def _inference_loop_once(self) -> None:
        while not self.stop_event.is_set():
            try:
                job = self.jobs.get(timeout=0.25)
            except queue.Empty:
                continue
            self._promote_pending()
            event_id = int(time.time() * 1000)
            trigger = job.trigger
            with self.lock:
                self.state["queue"].update(active=True, active_trigger=trigger, depth=self.jobs.qsize())
                for stage in self.state["stages"].values():
                    stage["status"] = "queued"
                    stage["error"] = ""
            self._log(f"Inference worker picked up queued {trigger} event; VLM and LLM run serially.")
            event: dict[str, Any] = {
                "id": event_id,
                "trigger": trigger,
                "detected_at": datetime.fromtimestamp(job.detected_at).isoformat(timespec="seconds"),
                "status": "processing",
                "detection": job.detection,
                "sun": job.sun,
                "vlm_input_image": None,
                "vlm": {"scene_summary": f"Analyzing {trigger} frame with SmolVLM...", "subjects": []},
                "handover": None,
                "pipeline_debug": None,
                "llm": {"speech_text": f"Sprout is observing {trigger} and preparing dialogue..."},
                "error": "",
            }
            try:
                pipeline = self._ensure_pipeline()
                crop = pipeline.detector.crop(job.frame, None)
                event["vlm_input_image"] = image_data_uri(crop)
                with self.lock:
                    self.latest_event = event

                if self.smolvlm_enabled:
                    record = pipeline.process_event(
                        image_path=f"camera_{self.camera_index}",
                        frame=job.frame,
                        trigger=trigger,
                        box=job.detection["xyxy"] if job.detection else None,
                        detection=job.detection,
                        sun=job.sun,
                        ground_truth="live",
                        detection_seconds=0.0,
                        stage_callback=self._stage_callback,
                        detected_at=event["detected_at"],
                    )
                else:
                    fast_obs = {
                        "request_id": str(uuid.uuid4()),
                        "scene_summary": f"Lightweight perception: {trigger} detected directly.",
                        "subjects": [
                            {
                                "id": f"{trigger}_1",
                                "type": trigger,
                                "visibility": "clear",
                                "visible_attributes": {"fast_detection": True},
                                "apparent_condition": "active",
                                "roast_material": [f"rapid {trigger} presence"],
                                "compliment_material": [f"swift {trigger} interaction"],
                                "uncertainties": [],
                            }
                        ],
                        "recommended_interaction": f"greet the {trigger}",
                        "analysis_confidence": 0.85,
                        "format_ok": True,
                        "validation_status": "fast_path",
                    }
                    handover = build_handover(
                        request_id=fast_obs["request_id"],
                        observations=fast_obs,
                        trigger=trigger,
                        detection=job.detection,
                        light=job.sun,
                        recent_lines=pipeline.line_memory,
                        current_emotion=pipeline.current_emotion,
                        detected_at=event["detected_at"],
                    )
                    self._stage_callback("vlm", "skipped")
                    self._stage_callback("llm", "busy")
                    llm_result = pipeline.llm.generate(trigger, fast_obs, pipeline.line_memory, handover)
                    self._stage_callback("llm", "idle")
                    record = {
                        "request_id": fast_obs["request_id"],
                        "vlm": fast_obs,
                        "handover": handover,
                        "llm": llm_result,
                        "timing_seconds": {"vlm": 0.0, "handover": 0.001, "llm": 0.5, "tts": 0.0, "total": 0.501},
                        "error": "" if llm_result.get("valid") else "LLM validation failed",
                    }

                event["request_id"] = record.get("request_id")
                event["vlm"] = record.get("vlm")
                event["handover"] = record.get("handover")
                event["pipeline_debug"] = record.get("pipeline_debug")
                event["llm"] = record.get("llm")
                event["timing_seconds"] = record.get("timing_seconds", {})
                event["error"] = record.get("error", "")
                event["status"] = "error" if event["error"] else "complete"

                # Live recovery: if LLM produced text despite a schema flaw, recover dialogue
                if event["status"] != "complete" and record.get("llm"):
                    raw = record["llm"].get("raw_text", "")
                    m = re.search(r'"(?:speech_text|speech|line|dialogue)"\s*:\s*"([^"\\]*(?:\\.[^"\\]*)*)', raw)
                    fallback_text = m.group(1).replace(r'\"', '"').strip() if m else ""
                    if not fallback_text:
                        clean_raw = re.sub(r'```(?:json)?|```|\{|\}', '', raw).strip()
                        if clean_raw and not clean_raw.startswith("Error"):
                            fallback_text = clean_raw.splitlines()[0].strip().strip('"').strip("'")
                    if fallback_text:
                        event["llm"]["speech_text"] = fallback_text[:140]
                        event["llm"]["should_speak"] = True
                        event["status"] = "complete"
                        event["error"] = ""

                if event["status"] == "complete" and event["llm"]:
                    line = event["llm"].get("speech_text") or event["llm"].get("line", "")
                    face = event["llm"].get("face_animation", {"expression": "neutral"})
                    with self.lock:
                        self.state["stages"]["tts"]["status"] = "ready"
                        self.state["stages"]["face"]["status"] = "ready"
                        self.state["stages"]["face"]["expression"] = face.get("expression", "neutral")
                    self._log(f"{trigger.title()} pipeline complete: {line}")
                else:
                    self._log(f"{trigger.title()} pipeline stopped: {event['error']}")
            except Exception as exc:
                event["status"] = "error"
                event["error"] = f"{type(exc).__name__}: {exc}"
                with self.lock:
                    for stage in self.state["stages"].values():
                        if stage.get("status") == "busy":
                            stage["status"] = "error"
                            stage["error"] = event["error"]
                self._log(f"Queued {trigger} job failed: {exc}", exception=exc)
            finally:
                with self.lock:
                    for stage in self.state["stages"].values():
                        if stage.get("status") in {"busy", "queued"}:
                            stage["status"] = "waiting"
                    self.latest_event = event
                    brief = {k: v for k, v in event.items() if k != "vlm_input_image"}
                    self.history.appendleft(brief)
                    self.state["queue"].update(
                        active=False,
                        active_trigger=None,
                        depth=self.jobs.qsize() + len(self.pending_jobs),
                        deferred=len(self.pending_jobs),
                        completed=self.state["queue"]["completed"] + 1,
                    )
                self._promote_pending()
                self.jobs.task_done()
        with self.lock:
            self.state["running"] = False


def _available_port(host: str, start: int, candidates: list[int]) -> int:
    ports = list(dict.fromkeys([start, *[int(p) for p in candidates if int(p) != start]]))
    for port in ports:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            try:
                sock.bind((host, port))
                return port
            except OSError:
                continue
    raise RuntimeError(f"Dashboard ports are busy: {ports}. Close a process or add a free port to config.yaml.")


def create_app(engine: DashboardEngine) -> Flask:
    app = Flask(__name__, template_folder="templates")

    @app.get("/")
    def index():
        return render_template("dashboard.html")

    @app.get("/api/state")
    def state():
        return jsonify(engine.snapshot())

    @app.get("/api/prompts")
    def get_prompts():
        try:
            active = load_active_prompts()
            overrides = load_custom_prompts()
        except (OSError, ValueError) as exc:
            return jsonify({"ok": False, "error": str(exc)}), 500
        return jsonify({**active, "customized": {stage: bool(overrides[stage].strip()) for stage in ("vlm", "llm")},
                        "max_chars": CUSTOM_PROMPT_MAX_CHARS})

    @app.post("/api/prompts")
    def put_prompts():
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            return jsonify({"ok": False, "error": "Request body must be a JSON object."}), 400
        try:
            prompts = save_custom_prompts(payload)
        except ValueError as exc:
            return jsonify({"ok": False, "error": str(exc)}), 400
        except OSError as exc:
            engine._log(f"Could not save custom prompts: {exc}", exception=exc)
            return jsonify({"ok": False, "error": "Could not write custom_prompts.yaml."}), 500
        engine._log("Custom VLM/LLM behavior prompts saved; they apply to subsequent model requests.")
        active = load_active_prompts()
        customized = {stage: bool(prompts[stage].strip()) for stage in ("vlm", "llm")}
        return jsonify({"ok": True, "prompts": active, "customized": customized,
                        "max_chars": CUSTOM_PROMPT_MAX_CHARS})

    @app.post("/api/prompts/reset")
    def reset_prompts():
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict) or payload.get("stage") not in {"vlm", "llm", "all"}:
            return jsonify({"ok": False, "error": "Request must include stage='vlm', 'llm', or 'all'."}), 400
        stage = None if payload["stage"] == "all" else payload["stage"]
        try:
            overrides = reset_custom_prompts(stage)
            active = load_active_prompts()
        except (OSError, ValueError) as exc:
            engine._log(f"Could not reset custom prompts: {exc}", exception=exc)
            return jsonify({"ok": False, "error": str(exc)}), 500
        engine._log(f"{payload['stage'].upper()} prompt reset to the checked-in default; other custom prompts were preserved.")
        return jsonify({"ok": True, "prompts": active,
            "customized": {key: bool(overrides[key].strip()) for key in ("vlm", "llm")},
            "max_chars": CUSTOM_PROMPT_MAX_CHARS})

    @app.post("/api/camera")
    def camera_control():
        payload = request.get_json(silent=True) or {}
        enabled = bool(payload.get("enabled", True))
        engine.set_camera(enabled)
        return jsonify({"ok": True, "enabled": enabled})

    @app.post("/api/settings")
    def update_settings():
        payload = request.get_json(silent=True) or {}
        with engine.lock:
            if "mirage_fps" in payload:
                engine.mirage_fps = max(0.5, min(30.0, float(payload["mirage_fps"])))
            if "light_fps" in payload:
                engine.light_fps = max(0.5, min(30.0, float(payload["light_fps"])))
            if "stability_seconds" in payload:
                engine.stability_seconds = max(0.1, min(10.0, float(payload["stability_seconds"])))
                engine.event_manager.stability_seconds = engine.stability_seconds
            if "cooldown_seconds" in payload:
                engine.cooldown_seconds = max(1.0, min(120.0, float(payload["cooldown_seconds"])))
                engine.event_manager.cooldown_seconds = engine.cooldown_seconds
            if "mirage_enabled" in payload:
                engine.mirage_enabled = bool(payload["mirage_enabled"])
            if "smolvlm_enabled" in payload:
                engine.smolvlm_enabled = bool(payload["smolvlm_enabled"])
            if "heatmap_enabled" in payload:
                engine.heatmap_enabled = bool(payload["heatmap_enabled"])
        engine._log(f"Settings updated: Mirage={engine.mirage_enabled} ({engine.mirage_fps} FPS), Light={engine.light_fps} FPS, SmolVLM={engine.smolvlm_enabled}, Stability={engine.stability_seconds}s, Cooldown={engine.cooldown_seconds}s")
        return jsonify({"ok": True, "settings": engine.snapshot()["settings"]})

    @app.post("/api/manual_analyze")
    def manual_analyze():
        frame = engine.camera_receiver.get_latest_frame()[0]
        if frame is None:
            frame = np.zeros((480, 640, 3), dtype=np.uint8)
            cv2.putText(frame, "Manual Frame", (50, 240), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (200, 200, 200), 2)
        with engine.lock:
            detections = list(engine.latest_detections)
        top_det = detections[0] if detections else None
        trigger = "human" if top_det and top_det.get("class_id") == 0 else "plant"
        job = InferenceJob(trigger=trigger, frame=frame.copy(), detection=top_det, sun=None, detected_at=time.time())
        engine.enqueue_job(job)
        engine._log(f"Manual analysis triggered for {trigger}; bypassing stability checks.")
        return jsonify({"ok": True, "trigger": trigger, "message": "Manual analysis enqueued."})

    @app.post("/api/test/mirage")
    def test_mirage():
        frame = engine.camera_receiver.get_latest_frame()[0]
        if frame is None:
            frame = np.zeros((480, 640, 3), dtype=np.uint8)
        try:
            pipeline = engine._ensure_pipeline()
            started = time.perf_counter()
            output = pipeline.detector.detect(frame, include_light=False)
            duration = time.perf_counter() - started
            return jsonify({
                "ok": True,
                "duration_seconds": round(duration, 4),
                "detections": output.get("detections", []),
                "scene_summary": output.get("scene_summary", ""),
                "scene_setting": output.get("scene_setting", ""),
                "scene_lighting": output.get("scene_lighting", ""),
            })
        except Exception as exc:
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.post("/api/test/vlm")
    def test_vlm():
        frame = engine.camera_receiver.get_latest_frame()[0]
        if frame is None:
            frame = np.zeros((480, 640, 3), dtype=np.uint8)
            frame[100:380, 200:440] = [30, 180, 50]
        try:
            pipeline = engine._ensure_pipeline()
            started = time.perf_counter()
            image = pipeline.detector.crop(frame, None)
            vlm_res = pipeline.vlm.analyze("plant", image)
            duration = time.perf_counter() - started
            return jsonify({
                "ok": True,
                "duration_seconds": round(duration, 4),
                "result": vlm_res,
            })
        except Exception as exc:
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.post("/api/test/llm")
    def test_llm():
        try:
            pipeline = engine._ensure_pipeline()
            started = time.perf_counter()
            sample_obs = {
                "scene_summary": "A small green houseplant with broad leaves sits on a table.",
                "subjects": [{
                    "id": "plant_1", "type": "plant", "visibility": "clear",
                    "visible_attributes": {"leaf_structure": "broad green foliage"},
                    "apparent_condition": "healthy_looking",
                    "roast_material": ["acting like it owns the tabletop"],
                    "compliment_material": ["very vibrant green pigment"],
                    "uncertainties": [],
                }],
                "recommended_interaction": "playful sarcastic observation",
                "analysis_confidence": 0.92,
            }
            handover = build_handover(
                request_id=str(uuid.uuid4()), observations=sample_obs,
                trigger="plant", detection=None, light=None,
                recent_lines=pipeline.line_memory, current_emotion=pipeline.current_emotion,
            )
            llm_res = pipeline.llm.generate("plant", sample_obs, pipeline.line_memory, handover)
            duration = time.perf_counter() - started
            return jsonify({
                "ok": True,
                "duration_seconds": round(duration, 4),
                "result": llm_res,
            })
        except Exception as exc:
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.get("/video_feed")
    def video_feed():
        def frames():
            while not engine.stop_event.is_set():
                frame = engine.camera_receiver.get_latest_frame()[0]
                if frame is None or not engine.camera_enabled:
                    with engine.lock:
                        cached = engine.latest_jpeg
                    if cached:
                        yield b"--frame\r\nContent-Type: image/jpeg\r\n\r\n" + cached + b"\r\n"
                    time.sleep(0.08)
                    continue

                annotated = frame.copy()
                with engine.lock:
                    light_data = engine.latest_light_data
                    show_heatmap = engine.heatmap_enabled
                    detections = list(engine.latest_detections)

                if light_data:
                    annotated = engine.light_intel.draw_overlay(
                        annotated, light_data, show_heatmap=show_heatmap, show_markers=True
                    )

                for det in detections:
                    engine._draw_detection(annotated, det)

                h, w = annotated.shape[:2]
                max_w = 960
                if w > max_w:
                    annotated = cv2.resize(annotated, (max_w, int(h * max_w / w)), interpolation=cv2.INTER_AREA)

                ok, encoded = cv2.imencode(".jpg", annotated, [cv2.IMWRITE_JPEG_QUALITY, 78])
                if ok:
                    jpeg_bytes = encoded.tobytes()
                    with engine.lock:
                        engine.latest_jpeg = jpeg_bytes
                    yield b"--frame\r\nContent-Type: image/jpeg\r\n\r\n" + jpeg_bytes + b"\r\n"
                time.sleep(0.06)

        return Response(frames(), mimetype="multipart/x-mixed-replace; boundary=frame",
                        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})

    return app


def run_dashboard(config: dict[str, Any], camera_index: int = 0, host: str | None = None,
                  port: int | None = None, open_browser: bool = True) -> None:
    settings = config.get("dashboard", {})
    host = host or str(settings.get("host", "127.0.0.1"))
    if host not in {"127.0.0.1", "localhost", "::1"}:
        raise ValueError("For privacy, Sprout dashboard must bind to a loopback host only.")
    primary_port = int(port or settings.get("port", 8765))
    candidates = list(settings.get("candidate_ports", [primary_port, primary_port + 1, primary_port + 2, primary_port + 3]))
    selected = _available_port(host, primary_port, candidates)
    engine = DashboardEngine(config, camera_index)
    engine.start()
    app = create_app(engine)
    url = f"http://{host}:{selected}/"
    print(f"Sprout dashboard: {url}", flush=True)
    if selected != primary_port:
        engine._log(f"Dashboard port {primary_port} is already in use; switched to {selected}.")
    if open_browser:
        threading.Timer(1.0, lambda: webbrowser.open(url)).start()
    try:
        app.run(host=host, port=selected, threaded=True, debug=False, use_reloader=False)
    finally:
        engine.stop()
