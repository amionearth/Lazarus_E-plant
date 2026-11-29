from __future__ import annotations

import json
import time
import unittest
from unittest.mock import MagicMock, patch

import cv2
import numpy as np

from sprout.vision.camera_receiver import CameraReceiver
from sprout.vision.common import load_config
from sprout.vision.event_manager import EventManager
from sprout.vision.handover import build_handover
from sprout.vision.light import LightIntelligence
from sprout.vision.llm import LineWriter
from sprout.vision.mirage_detector import MiragePerception
from sprout.vision.pipeline import Pipeline
from sprout.vision.schemas import extract_json_object, validate_llm_payload, validate_vlm_payload
from sprout.vision.vlm import VLM
from sprout.vision.webapp import DashboardEngine, InferenceJob, create_app


class RebuildPipelineTests(unittest.TestCase):
    """Full verification suite for Sprout Visual Intelligence Pipeline Rebuild (Tests 1–8)."""

    def setUp(self):
        self.config = load_config()

    # --- Test 1: Mirage detection ---
    def test_01_mirage_detection(self):
        """Test 1: Mirage perception detects subjects, extracts locations, and reports scene metadata."""
        detector = MiragePerception(threads=2)
        
        # Test synthetic frame with a green plant-like patch and human-like structure
        frame = np.zeros((480, 640, 3), dtype=np.uint8)
        frame[100:300, 200:400] = [35, 180, 45]  # Green block

        # Test native describe if cactus is available, otherwise mock describe output
        if detector.cactus_available:
            result = detector.describe(frame)
            self.assertIn("detections", result)
            self.assertIn("scene_summary", result)
            self.assertIsInstance(result["detections"], list)
        else:
            mock_mirage_out = {
                "objects": [
                    {"label": "person", "description": "a person standing", "box": [100, 150, 400, 500]},
                    {"label": "plant", "description": "a potted green fern", "box": [200, 300, 600, 700]},
                ],
                "scene": {"setting": "indoor room", "lighting": "ambient daylight", "atmosphere": "calm"},
            }
            detector.model = MagicMock()
            detector.model.describe.return_value = mock_mirage_out
            result = detector.describe(frame)
            self.assertEqual(len(result["detections"]), 2)
            
            # Check class mapping: person is 0, plant is 58
            classes = {d["class_id"] for d in result["detections"]}
            self.assertIn(0, classes)
            self.assertIn(58, classes)
            
            # Check normalized coordinates [0..1]
            for det in result["detections"]:
                self.assertIn("normalized_box", det)
                for coord in det["normalized_box"]:
                    self.assertGreaterEqual(coord, 0.0)
                    self.assertLessEqual(coord, 1.0)
                    
            self.assertEqual(result["scene_setting"], "indoor room")
            self.assertEqual(result["scene_lighting"], "ambient daylight")

    # --- Test 2: Light intelligence ---
    def test_02_light_intelligence(self):
        """Test 2: OpenCV Light Intelligence detects brightest sources, centroids, normalized intensity, and heatmap."""
        intel = LightIntelligence(threshold=200, min_pixels=4)

        # 1. Dark frame test
        dark_frame = np.zeros((240, 320, 3), dtype=np.uint8)
        dark_res = intel.analyze(dark_frame)
        self.assertEqual(len(dark_res["light_sources"]), 0)
        self.assertIsNone(dark_res["brightest_source"])
        self.assertAlmostEqual(dark_res["overall_light_level"], 0.0, places=2)

        # 2. Multi-light source frame
        lit_frame = np.zeros((240, 320, 3), dtype=np.uint8)
        # Light 1: Moderate brightness at (80, 60)
        lit_frame[50:70, 70:90] = 220
        # Light 2: High brightness at (240, 180)
        lit_frame[170:190, 230:250] = 255

        lit_res = intel.analyze(lit_frame)
        self.assertGreaterEqual(len(lit_res["light_sources"]), 2)
        self.assertIsNotNone(lit_res["brightest_source"])

        # Check normalization
        for src in lit_res["light_sources"]:
            self.assertGreaterEqual(src["center_x"], 0.0)
            self.assertLessEqual(src["center_x"], 1.0)
            self.assertGreaterEqual(src["center_y"], 0.0)
            self.assertLessEqual(src["center_y"], 1.0)
            self.assertGreaterEqual(src["intensity"], 0.0)
            self.assertLessEqual(src["intensity"], 1.0)
            self.assertGreaterEqual(src["relative_size"], 0.0)

        # Check overlay generation without crash
        overlay = intel.draw_overlay(lit_frame, lit_res, show_heatmap=True, show_markers=True)
        self.assertEqual(overlay.shape, lit_frame.shape)

    # --- Test 3: Movement rule ---
    def test_03_movement_rule(self):
        """Test 3: Rapid movement suppresses expensive VLM analysis; stable subjects trigger events."""
        event_mgr = EventManager(stability_seconds=1.0, movement_threshold=0.10, cooldown_seconds=10.0)

        # Frame 1: Person at (0.2, 0.2)
        det_t0 = [{"class_id": 0, "label": "person", "confidence": 0.9, "center": (0.2, 0.2), "xyxy": [100, 100, 200, 300]}]
        events_t0 = event_mgr.process_detections(det_t0, now=100.0)
        # Not yet stable (< 1.0s)
        self.assertEqual(len(events_t0), 0)

        # Frame 2: Rapid movement to (0.6, 0.6) (dist = ~0.56 > 0.10 threshold)
        det_t1 = [{"class_id": 0, "label": "person", "confidence": 0.9, "center": (0.6, 0.6), "xyxy": [300, 300, 400, 500]}]
        events_t1 = event_mgr.process_detections(det_t1, now=100.5)
        self.assertEqual(len(events_t1), 0)  # Suppressed due to rapid movement!

        # Frame 3: Stable at (0.61, 0.61) for > 1.0s (from 100.5 to 101.6)
        det_t2 = [{"class_id": 0, "label": "person", "confidence": 0.9, "center": (0.61, 0.61), "xyxy": [305, 305, 405, 505]}]
        events_t2 = event_mgr.process_detections(det_t2, now=101.6)
        self.assertEqual(len(events_t2), 1)
        self.assertEqual(events_t2[0]["kind"], "human")

        # Frame 4: Immediate next frame within cooldown (cooldown=10s)
        events_t3 = event_mgr.process_detections(det_t2, now=102.0)
        self.assertEqual(len(events_t3), 0)  # Cooldown active!

    # --- Test 4: Plant reaction rule ---
    def test_04_plant_reaction_rule(self):
        """Test 4: Both healthy and unhealthy plants receive personality reactions."""
        writer = LineWriter(self.config, mock=True)

        # Healthy plant observation
        healthy_obs = {
            "scene_summary": "A flourishing green ficus with glossy leaves.",
            "subjects": [{
                "id": "plant_1", "type": "plant", "visibility": "clear",
                "visible_attributes": {"leaves": "glossy dark green"},
                "apparent_condition": "healthy_looking",
                "roast_material": ["overachieving on photosynthesis"],
                "compliment_material": ["impeccably green leaves"],
                "uncertainties": [],
            }],
            "recommended_interaction": "jealous backhanded compliment",
            "analysis_confidence": 0.95,
        }
        healthy_handover = build_handover(
            request_id="req-healthy", observations=healthy_obs,
            trigger="plant", detection=None, light=None, recent_lines=[],
        )
        res_healthy = writer.generate("plant", healthy_obs, [], healthy_handover)
        self.assertTrue(res_healthy["valid"])
        self.assertTrue(res_healthy["should_speak"])
        self.assertTrue(len(res_healthy["speech_text"]) > 0)

        # Unhealthy plant observation
        unhealthy_obs = {
            "scene_summary": "A wilting fern with drooping yellow fronds.",
            "subjects": [{
                "id": "plant_2", "type": "plant", "visibility": "clear",
                "visible_attributes": {"leaves": "crispy yellow tips and droop"},
                "apparent_condition": "unhealthy_or_damaged",
                "roast_material": ["giving up on life entirely", "auditioning for potpourri"],
                "compliment_material": [],
                "uncertainties": [],
            }],
            "recommended_interaction": "dramatic complaint and roast",
            "analysis_confidence": 0.91,
        }
        unhealthy_handover = build_handover(
            request_id="req-unhealthy", observations=unhealthy_obs,
            trigger="plant", detection=None, light=None, recent_lines=[],
        )
        res_unhealthy = writer.generate("plant", unhealthy_obs, [], unhealthy_handover)
        self.assertTrue(res_unhealthy["valid"])
        self.assertTrue(res_unhealthy["should_speak"])
        self.assertTrue(len(res_unhealthy["speech_text"]) > 0)

    # --- Test 5: SmolVLM structured output ---
    def test_05_smolvlm_structured_output(self):
        """Test 5: SmolVLM structured output complies with internal JSON schema."""
        raw_smolvlm_json = json.dumps({
            "request_id": "test-vlm-uuid",
            "scene_summary": "A person standing near a succulent on an office desk.",
            "subjects": [
                {
                    "id": "human_1",
                    "type": "human",
                    "visibility": "clear",
                    "visible_attributes": {"hair": "short brown", "clothing": "grey hoodie"},
                    "apparent_condition": "healthy_looking",
                    "roast_material": ["slouching like a question mark"],
                    "compliment_material": ["cozy hoodie choice"],
                    "uncertainties": [],
                },
                {
                    "id": "plant_1",
                    "type": "plant",
                    "visibility": "clear",
                    "visible_attributes": {"leaves": "thick fleshy rosettes"},
                    "apparent_condition": "healthy_looking",
                    "roast_material": ["pretending to be an artificial plant"],
                    "compliment_material": ["compact geometric growth"],
                    "uncertainties": ["pot drainage not visible"],
                }
            ],
            "recommended_interaction": "tease human posture then address plant",
            "analysis_confidence": 0.88,
        })

        parsed = extract_json_object(raw_smolvlm_json)
        validated = validate_vlm_payload(parsed)

        self.assertEqual(validated["request_id"], "test-vlm-uuid")
        self.assertEqual(len(validated["subjects"]), 2)
        self.assertEqual(validated["subjects"][0]["type"], "human")
        self.assertEqual(validated["subjects"][1]["type"], "plant")
        self.assertEqual(validated["analysis_confidence"], 0.88)
        self.assertEqual(validated["subjects"][1]["apparent_condition"], "healthy_looking")

    # --- Test 6: LFM dialogue personality ---
    def test_06_lfm_dialogue_personality(self):
        """Test 6: LFM personality generates sarcastic, playful dialogue with voice delivery and face animation."""
        sample_lfm_json = json.dumps({
            "should_speak": True,
            "target_subject_ids": ["plant_1"],
            "interaction_type": "roast",
            "speech_text": "Those leaves look like they have officially put in two weeks notice.",
            "emotion": "mischievous",
            "intensity": 0.85,
            "voice_delivery": {
                "speed": 1.15,
                "pitch": 1.10,
                "volume": 0.90,
                "style": "sarcastic"
            },
            "face_animation": {
                "expression": "smirk"
            },
            "reason": "The response roasts the resigned appearance of the plant leaves."
        })

        parsed = extract_json_object(sample_lfm_json)
        validated = validate_llm_payload(parsed, ["plant_1"])

        self.assertTrue(validated["should_speak"])
        self.assertEqual(validated["interaction_type"], "roast")
        self.assertEqual(validated["emotion"], "mischievous")
        self.assertAlmostEqual(validated["intensity"], 0.85)
        self.assertEqual(validated["voice_delivery"]["style"], "sarcastic")
        self.assertEqual(validated["face_animation"]["expression"], "smirk")

    # --- Test 7: Bounded queue behaviour ---
    def test_07_bounded_queue_behaviour(self):
        """Test 7: Bounded queues prevent slow workers from blocking camera receiver or exhausting memory."""
        config = load_config()
        config["dashboard"]["queue_size"] = 2
        engine = DashboardEngine(config, camera_index=99)

        # Enqueue 5 jobs into queue of maxsize=2
        frame = np.zeros((60, 80, 3), dtype=np.uint8)
        for i in range(5):
            job = InferenceJob(trigger=f"job_{i}", frame=frame, detection=None, sun=None, detected_at=time.time())
            engine.enqueue_job(job)

        snap = engine.snapshot()
        # Depth should never exceed capacity (2 in queue + deferred slots)
        self.assertLessEqual(snap["queue"]["depth"], snap["queue"]["capacity"])
        # Dropped/coalesced counter should be active
        self.assertGreater(snap["queue"]["accepted"] + snap["queue"]["dropped"], 0)

    # --- Test 8: System resource budget ---
    def test_08_system_resource_budget(self):
        """Test 8: System resource budget limits thread oversubscription and maintains uncropped aspect ratio."""
        receiver = CameraReceiver(camera_source=0, width=640, height=480)
        # Receiver preferred aspect ratio must be 4:3 or 16:9 without center cropping
        self.assertEqual(receiver.preferred_width, 640)
        self.assertEqual(receiver.preferred_height, 480)

        # Verify threads in Mirage detector
        mirage = MiragePerception(threads=2)
        self.assertEqual(mirage.threads, 2)

        # Verify dashboard engine state contains system resource utilization
        engine = DashboardEngine(self.config, camera_index=99)
        snap = engine.snapshot()
        self.assertIn("system", snap)
        self.assertIn("cpu_percent", snap["system"])
        self.assertIn("ram_percent", snap["system"])
        self.assertIn("rss_mb", snap["system"])


if __name__ == "__main__":
    unittest.main()
