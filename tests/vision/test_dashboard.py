import threading
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
from PIL import Image

from sprout.vision.common import CUSTOM_PROMPT_MAX_CHARS, load_config, load_prompt_defaults
from sprout.vision.webapp import DashboardEngine, InferenceJob, create_app


class FakeDetector:
    def crop(self, frame, box=None):
        return Image.new("RGB", (32, 32), "green")


class SerialPipeline:
    def __init__(self):
        self.detector = FakeDetector()
        self.lock = threading.Lock()
        self.active = 0
        self.max_active = 0

    def process_event(self, *, trigger, stage_callback=None, **kwargs):
        with self.lock:
            self.active += 1
            self.max_active = max(self.max_active, self.active)
        if stage_callback:
            stage_callback("vlm", "busy")
        time.sleep(0.025)
        if stage_callback:
            stage_callback("vlm", "idle")
            stage_callback("llm", "busy")
        time.sleep(0.025)
        if stage_callback:
            stage_callback("llm", "idle")
        with self.lock:
            self.active -= 1
        return {"vlm": {"raw_text": "DESCRIPTION: green plant", "labels": {}, "used_fallback": False},
                "llm": {"line": f"A little {trigger} test line.", "seed": 1},
                "timing_seconds": {"total": 0.05}}


class DashboardTests(unittest.TestCase):
    def test_ui_and_state_api(self):
        engine = DashboardEngine(load_config(), camera_index=7)
        client = create_app(engine).test_client()
        page = client.get("/")
        self.assertEqual(page.status_code, 200)
        self.assertIn(b"WHAT THE ML SEES", page.data)
        self.assertIn(b"WHAT THE VLM SEES", page.data)
        self.assertIn(b"WHAT THE LLM WRITES", page.data)
        self.assertIn(b"PIPELINE INSPECTOR", page.data)
        self.assertIn(b"CUSTOM BEHAVIOR PROMPTS", page.data)
        self.assertIn(b"VLM GUIDANCE", page.data)
        self.assertIn(b"RESET VLM TO DEFAULT", page.data)
        self.assertIn(b"LIGHT SCAN", page.data)
        self.assertIn(b"no TTS", page.data)
        status = client.get("/api/state")
        self.assertEqual(status.status_code, 200)
        self.assertEqual(status.json["queue"]["capacity"], 7)
        self.assertEqual(status.json["ml"]["light_scan_interval_seconds"], 20)

    def test_custom_prompt_routes_validate_and_persist_locally(self):
        engine = DashboardEngine(load_config(), camera_index=7)
        client = create_app(engine).test_client()
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "custom_prompts.yaml"
            with patch("sprout.vision.common.CUSTOM_PROMPTS_PATH", path):
                initial = client.get("/api/prompts")
                self.assertEqual(initial.status_code, 200)
                self.assertEqual(initial.json["vlm"], load_prompt_defaults()["vlm"])
                self.assertFalse(initial.json["customized"]["vlm"])
                saved = client.post("/api/prompts", json={"vlm": "Describe plants clearly.",
                                                            "llm": "Use gentle humor."})
                self.assertEqual(saved.status_code, 200)
                self.assertTrue(saved.json["ok"])
                self.assertEqual(client.get("/api/prompts").json["llm"], "Use gentle humor.")
                partial = client.post("/api/prompts", json={"vlm": "Updated VLM only."})
                self.assertEqual(partial.json["prompts"]["llm"], "Use gentle humor.")
                reset = client.post("/api/prompts/reset", json={"stage": "vlm"})
                self.assertEqual(reset.status_code, 200)
                self.assertEqual(reset.json["prompts"]["vlm"], load_prompt_defaults()["vlm"])
                self.assertEqual(reset.json["prompts"]["llm"], "Use gentle humor.")
                self.assertFalse(reset.json["customized"]["vlm"])
                self.assertTrue(reset.json["customized"]["llm"])
                self.assertEqual(client.post("/api/prompts/reset", json={"stage": "bogus"}).status_code, 400)
                bad_type = client.post("/api/prompts", json={"llm": ["not text"]})
                self.assertEqual(bad_type.status_code, 400)
                too_long = client.post("/api/prompts", json={"vlm": "x" * (CUSTOM_PROMPT_MAX_CHARS + 1)})
                self.assertEqual(too_long.status_code, 400)
                self.assertTrue(path.is_file())

    def test_light_scanner_queues_one_unified_event_without_yolo(self):
        engine = DashboardEngine(load_config(), camera_index=7)
        frame = np.zeros((120, 200, 3), dtype=np.uint8)
        frame[20:25, 30:35] = 255
        frame[60:68, 160:168] = 255
        light = engine.light_detector.bright_blob(frame)
        self.assertTrue(light["detected"])
        engine._handle_light(frame, light)
        self.assertEqual(engine.jobs.qsize(), 1)
        job = engine.jobs.get_nowait()
        self.assertEqual(job.trigger, "sun")
        self.assertIsNotNone(job.sun)

    def test_pipeline_initialization_is_single_flight(self):
        engine = DashboardEngine(load_config(), camera_index=7)
        count = {"detectors": 0}
        count_lock = threading.Lock()
        class CountingDetector:
            def __init__(self, _config):
                with count_lock:
                    count["detectors"] += 1
                time.sleep(0.03)
                self.weights_used = "fake.pt"
        class FakePipeline:
            def __init__(self, _config, detector):
                self.detector = detector
        results = []
        with patch("sprout.vision.webapp.Detector", CountingDetector), \
             patch("sprout.vision.webapp.Pipeline", FakePipeline):
            threads = [threading.Thread(target=lambda: results.append(engine._ensure_pipeline()))
                       for _ in range(2)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join(timeout=2)
        self.assertEqual(count["detectors"], 1)
        self.assertEqual(len(results), 2)
        self.assertIs(results[0], results[1])

    def test_inference_jobs_are_serialized(self):
        engine = DashboardEngine(load_config(), camera_index=7)
        fake = SerialPipeline()
        engine.pipeline = fake
        engine.jobs.put(InferenceJob("plant", np.zeros((24, 24, 3), dtype=np.uint8), None, None, time.time()))
        engine.jobs.put(InferenceJob("sun", np.zeros((24, 24, 3), dtype=np.uint8), None, None, time.time()))
        engine.inference_thread.start()
        deadline = time.time() + 3
        while engine.jobs.unfinished_tasks and time.time() < deadline:
            time.sleep(0.01)
        engine.stop_event.set()
        engine.inference_thread.join(timeout=2)
        self.assertEqual(engine.jobs.unfinished_tasks, 0)
        self.assertEqual(fake.max_active, 1)
        self.assertEqual(engine.state["queue"]["completed"], 2)
        self.assertEqual(engine.latest_event["status"], "complete")

    def test_full_queue_defers_and_processes_trigger_classes(self):
        config = load_config()
        config["dashboard"]["queue_size"] = 1
        engine = DashboardEngine(config, camera_index=7)
        fake = SerialPipeline()
        engine.pipeline = fake
        for trigger in ("plant", "human", "sun"):
            engine.enqueue_job(InferenceJob(trigger, np.zeros((24, 24, 3), dtype=np.uint8), None, None, time.time()))
        self.assertEqual(engine.jobs.qsize(), 1)
        self.assertEqual(len(engine.pending_jobs), 2)
        engine.inference_thread.start()
        deadline = time.time() + 3
        while engine.state["queue"]["completed"] < 3 and time.time() < deadline:
            time.sleep(0.01)
        engine.stop_event.set()
        engine.inference_thread.join(timeout=2)
        self.assertEqual(engine.state["queue"]["completed"], 3)
        self.assertEqual(fake.max_active, 1)
        self.assertEqual(len(engine.history), 3)

    def test_interactive_controls_and_endpoints(self):
        engine = DashboardEngine(load_config(), camera_index=7)
        app = create_app(engine)
        client = app.test_client()

        # 1. Update settings endpoint
        resp = client.post("/api/settings", json={
            "mirage_fps": 5.0,
            "light_fps": 8.0,
            "stability_seconds": 1.5,
            "cooldown_seconds": 20.0,
            "heatmap_enabled": False,
            "mirage_enabled": True,
            "smolvlm_enabled": False,
        })
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp.json["ok"])
        settings = resp.json["settings"]
        self.assertEqual(settings["mirage_fps"], 5.0)
        self.assertEqual(settings["light_fps"], 8.0)
        self.assertEqual(settings["stability_seconds"], 1.5)
        self.assertEqual(settings["cooldown_seconds"], 20.0)
        self.assertFalse(settings["heatmap_enabled"])
        self.assertFalse(settings["smolvlm_enabled"])

        # 2. Manual analyze endpoint
        resp = client.post("/api/manual_analyze")
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp.json["ok"])
        self.assertEqual(engine.jobs.qsize(), 1)

        # 3. Test Mirage endpoint
        fake = SerialPipeline()
        engine.pipeline = fake
        fake.detector.detect = lambda frame, **kwargs: {"detections": [], "scene_summary": "test scene", "scene_setting": "room", "scene_lighting": "soft"}
        resp = client.post("/api/test/mirage")
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp.json["ok"])
        self.assertEqual(resp.json["scene_summary"], "test scene")

        # 4. Test LLM endpoint
        from unittest.mock import MagicMock
        fake.llm = MagicMock()
        fake.llm.generate.return_value = {"valid": True, "speech_text": "Sarcastic test line"}
        fake.line_memory = []
        fake.current_emotion = "mischievous"
        resp = client.post("/api/test/llm")
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp.json["ok"])


if __name__ == "__main__":
    unittest.main()
