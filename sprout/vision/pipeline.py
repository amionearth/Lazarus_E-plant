from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
from time import perf_counter
from typing import Any, Callable

from .detector import Detector
from .handover import build_handover, handover_json
from .llm import LineWriter
from .vlm import VLM


class Pipeline:
    def __init__(self, config: dict[str, Any], *, mock_vlm: bool = False, mock_llm: bool = False,
                 seed: int | None = None, detector: Detector | None = None):
        self.config = config
        self.detector = detector or Detector(config)
        self.vlm = VLM(config, mock=mock_vlm)
        self.llm = LineWriter(config, mock=mock_llm, seed=seed)
        self.mock_vlm = mock_vlm
        self.mock_llm = mock_llm
        self.line_memory: list[str] = []
        self.current_emotion = "neutral"

    def detect(self, image: str | Path | Any, *, include_light: bool = True) -> dict[str, Any]:
        started = perf_counter()
        output = self.detector.detect(image, include_light=include_light)
        output["timing_seconds"] = perf_counter() - started
        return output

    def process_event(self, *, image_path: str | Path, frame: Any, trigger: str,
                      box: list[float] | None, detection: dict[str, Any] | None = None,
                      sun: dict[str, Any] | None = None, ground_truth: str = "unknown",
                      detection_seconds: float = 0.0, repeat_index: int = 1,
                      stage_callback: Callable[[str, str], None] | None = None,
                      detected_at: str | None = None) -> dict[str, Any]:
        # Send the full camera frame so the VLM can distinguish multiple subjects;
        # the detector box remains context, not an instruction to crop away other subjects.
        image = self.detector.crop(frame, None)
        request_id = str(uuid.uuid4())
        t0 = perf_counter()
        if stage_callback:
            stage_callback("vlm", "busy")
        vlm_result = self.vlm.analyze(trigger, image)
        vlm_seconds = perf_counter() - t0
        if not vlm_result.get("format_ok"):
            if stage_callback:
                stage_callback("vlm", "error")
            error = "VLM JSON validation failed; LLM was not called: " + str(vlm_result.get("validation_error", "invalid output"))
            timings = {"detector": detection_seconds, "vlm": vlm_seconds, "handover": 0.0,
                       "llm": 0.0, "tts": 0.0, "total": detection_seconds + vlm_seconds}
            debug = {
                "request_id": request_id, "vlm_request": vlm_result.get("request"),
                "vlm_response": vlm_result.get("raw_text", ""),
                "vlm_validation_status": vlm_result.get("validation_status", "invalid"),
                "vlm_validation_error": vlm_result.get("validation_error", ""),
                "handover_payload": None, "llm_request": None, "llm_response": None,
                "llm_validation_status": "not_run", "final_speech_text": "",
                "emotion": None, "tts_status": "not_configured", "timing_seconds": timings,
            }
            return {
                "request_id": request_id, "image": str(image_path), "ground_truth": ground_truth,
                "trigger": trigger, "detection": detection, "sun": sun, "repeat_index": repeat_index,
                "vlm": vlm_result, "handover": None, "llm": None,
                "pipeline_debug": debug, "timing_seconds": timings, "error": error,
            }
        if stage_callback:
            stage_callback("vlm", "idle")
        if trigger in {"human", "plant"} and not vlm_result.get("subjects"):
            summary = vlm_result.get("scene_summary") or f"A visible {trigger} in front of the camera."
            vlm_result["subjects"] = [{
                "id": f"{trigger}_1",
                "type": trigger,
                "visibility": "clear",
                "visible_attributes": {"body_shape": "visible build and posture", "description": summary},
                "apparent_condition": "healthy_looking" if trigger == "plant" else "uncertain",
                "roast_material": [summary[:80]] if summary else ["visible appearance"],
                "compliment_material": ["fit build or good posture" if trigger == "human" else "healthy green foliage"],
                "uncertainties": [],
            }]
        handover_started = perf_counter()
        handover = build_handover(request_id=request_id, observations=vlm_result,
            trigger=trigger, detection=detection, light=sun,
            recent_lines=self.line_memory, current_emotion=self.current_emotion,
            detected_at=detected_at)
        handover_seconds = perf_counter() - handover_started
        t0 = perf_counter()
        if stage_callback:
            stage_callback("llm", "busy")
        llm_result = self.llm.generate(trigger, vlm_result, self.line_memory, handover)
        llm_seconds = perf_counter() - t0
        if llm_result.get("valid"):
            self.current_emotion = str(llm_result.get("emotion", self.current_emotion))
            if stage_callback:
                stage_callback("llm", "idle")
            error = ""
        else:
            if stage_callback:
                stage_callback("llm", "error")
            error = "LLM JSON validation failed: " + str(llm_result.get("validation_error", "invalid output"))
        timings = {
            "detector": detection_seconds, "vlm": vlm_seconds, "handover": handover_seconds,
            "llm": llm_seconds, "tts": 0.0,
            "total": detection_seconds + vlm_seconds + handover_seconds + llm_seconds,
        }
        debug = {
            "request_id": request_id,
            "vlm_request": vlm_result.get("request"),
            "vlm_response": vlm_result.get("raw_text", ""),
            "vlm_observations": {key: vlm_result.get(key) for key in (
                "scene_summary", "subjects", "recommended_interaction", "analysis_confidence")},
            "vlm_validation_status": vlm_result.get("validation_status", "unknown"),
            "vlm_validation_error": vlm_result.get("validation_error", ""),
            "handover_payload": handover,
            "llm_request": llm_result.get("request"),
            "llm_response": {key: value for key, value in llm_result.items() if key != "request"},
            "llm_validation_status": llm_result.get("validation_status", "invalid"),
            "llm_validation_error": llm_result.get("validation_error", ""),
            "final_speech_text": llm_result.get("speech_text", ""),
            "emotion": llm_result.get("emotion"),
            "tts_status": "not_configured",
            "face_status": "not_configured",
            "timing_seconds": timings,
        }
        return {
            "request_id": request_id, "image": str(image_path), "ground_truth": ground_truth,
            "trigger": trigger, "detection": detection, "sun": sun, "repeat_index": repeat_index,
            "vlm": vlm_result, "handover": handover, "handover_json": handover_json(handover),
            "llm": llm_result, "pipeline_debug": debug, "timing_seconds": timings, "error": error,
        }

    def process_image(self, image_path: str | Path, ground_truth: str = "unknown",
                      repeats: int = 1) -> list[dict[str, Any]]:
        image_path = Path(image_path)
        records: list[dict[str, Any]] = []
        for repeat in range(1, max(1, repeats) + 1):
            try:
                output = self.detect(image_path)
            except Exception as exc:
                records.append({"image": str(image_path), "ground_truth": ground_truth,
                                "trigger": "error", "error": str(exc), "repeat_index": repeat,
                                "timing_seconds": {"detector": 0.0, "vlm": 0.0, "handover": 0.0,
                                                   "llm": 0.0, "tts": 0.0, "total": 0.0}})
                continue
            events: list[tuple[str, list[float] | None, dict[str, Any] | None, dict[str, Any] | None]] = []
            for det in output["detections"]:
                trigger = "human" if det["class_id"] == 0 else "plant" if det["class_id"] == 58 else None
                if trigger:
                    events.append((trigger, det["xyxy"], det, None))
            sun = output["sun"]
            if sun["detected"]:
                events.append(("sun", None, None, sun))
            if not events:
                records.append({"image": str(image_path), "ground_truth": ground_truth,
                    "trigger": "no_trigger", "detection": None, "sun": sun,
                    "repeat_index": repeat, "vlm": None, "llm": None,
                    "timing_seconds": {"detector": output["timing_seconds"], "vlm": 0.0,
                        "handover": 0.0, "llm": 0.0, "tts": 0.0, "total": output["timing_seconds"]}, "error": ""})
                continue
            for trigger, box, det, sun_info in events:
                try:
                    record = self.process_event(image_path=image_path, frame=output["frame"], trigger=trigger,
                        box=box, detection=det, sun=sun_info, ground_truth=ground_truth,
                        detection_seconds=output["timing_seconds"], repeat_index=repeat)
                except Exception as exc:
                    record = {"image": str(image_path), "ground_truth": ground_truth,
                        "trigger": trigger, "detection": det, "sun": sun_info,
                        "repeat_index": repeat, "vlm": None, "llm": None,
                        "timing_seconds": {"detector": output["timing_seconds"], "vlm": 0.0,
                            "handover": 0.0, "llm": 0.0, "tts": 0.0, "total": output["timing_seconds"]},
                        "error": f"{type(exc).__name__}: {exc}"}
                records.append(record)
        return records
