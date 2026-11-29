import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import httpx
import numpy as np
from PIL import Image

from sprout.vision.cli import make_parser
from sprout.vision.common import (CUSTOM_PROMPT_MAX_CHARS, LocalChatClient, load_active_prompts,
                                load_config, load_custom_prompts, load_prompt_defaults,
                                local_base_url, reset_custom_prompts, save_custom_prompts)
from sprout.vision.detector import Detector, IntervalGate, TriggerTracker
from sprout.vision.handover import build_handover
from sprout.vision.llm import LineWriter
from sprout.vision.pipeline import Pipeline
from sprout.vision.schemas import SchemaError, extract_json_object, validate_llm_payload, validate_vlm_payload
from sprout.vision.vlm import parse_labelled, VLM


def observations(subjects=None):
    return {
        "scene_summary": "A person stands beside two potted plants.",
        "subjects": subjects if subjects is not None else [
            {"id": "human_1", "type": "human", "visibility": "clear",
             "visible_attributes": {"body_shape": "broad silhouette", "clothing": "blue jacket"},
             "roast_material": ["blue jacket and mug combination"], "compliment_material": ["blue jacket"], "uncertainties": []},
            {"id": "plant_1", "type": "plant", "visibility": "partial",
             "visible_attributes": {"leaf_condition": ["some yellowing", "some green leaves"]},
             "apparent_condition": "uncertain", "roast_material": ["several yellow leaves"],
             "compliment_material": ["some leaves remain green"], "uncertainties": ["soil moisture cannot be seen"]},
            {"id": "plant_2", "type": "plant", "visibility": "clear",
             "visible_attributes": {"structure": "upright stems"}, "apparent_condition": "healthy_looking",
             "roast_material": ["upright stems"], "compliment_material": [], "uncertainties": []},
        ],
        "recommended_interaction": "address the person and plants separately",
        "analysis_confidence": 0.82,
    }


def llm_response(targets=None, speech="That blue jacket is making a very bold visual argument.", **overrides):
    result = {
        "should_speak": True,
        "target_subject_ids": targets if targets is not None else ["human_1"],
        "interaction_type": "roast",
        "speech_text": speech,
        "emotion": "mischievous",
        "intensity": 0.7,
        "voice_delivery": {"speed": 1.0, "pitch": 1.0, "volume": 0.8, "style": "sarcastic"},
        "face_animation": {"expression": "smirk", "eye_movement": "look_at_target", "mouth_animation": "speaking"},
        "reason": "The response references visible clothing material.",
    }
    result.update(overrides)
    return result


class CoreTests(unittest.TestCase):
    def test_legacy_vlm_parser_remains_available_for_historical_reports(self):
        raw = """**DESCRIPTION:** Green plant in pot
**WHAT_IT_IS:** fern
**HEALTH:** healthy
**ROAST_ANGLES:** leafy gossip; tiny jungle; dramatic pot
**COMPLIMENT_ANGLES:** vivid leaves; lovely shape
"""
        parsed = parse_labelled(raw, "plant")
        self.assertTrue(parsed["format_ok"])
        self.assertEqual(parsed["labels_missing"], [])
        self.assertEqual(len(parsed["angles"]["ROAST_ANGLES"]), 3)

    def test_legacy_vlm_parser_missing_labels_does_not_crash(self):
        parsed = parse_labelled("DESCRIPTION: A sunny window", "sun")
        self.assertFalse(parsed["format_ok"])
        self.assertIn("DIRECTION", parsed["labels_missing"])

    def test_json_extraction_and_structured_schema_validation(self):
        parsed = validate_vlm_payload(extract_json_object("Result:\n```json\n" + json.dumps(observations()) + "\n```"))
        self.assertEqual(len(parsed["subjects"]), 3)
        self.assertEqual(parsed["subjects"][1]["uncertainties"], ["soil moisture cannot be seen"])
        self.assertTrue(validate_vlm_payload({**observations(), "subjects": []})["subjects"] == [])

    def test_vlm_schema_rejects_invalid_subjects_and_confidence(self):
        bad = observations()
        bad["subjects"] = [{"id": "human_1", "type": "plant", "visibility": "maybe"}]
        with self.assertRaises(SchemaError):
            validate_vlm_payload(bad)
        with self.assertRaises(SchemaError):
            validate_vlm_payload({**observations(), "analysis_confidence": 1.4})
        duplicate = observations()
        duplicate["subjects"].append(duplicate["subjects"][0])
        with self.assertRaises(SchemaError):
            validate_vlm_payload(duplicate)

    def test_llm_json_parse_and_line_validation(self):
        self.assertEqual(LineWriter._parse_line('{"speech_text":"Hello, leaf!"}'), "Hello, leaf!")
        self.assertTrue(LineWriter.validate("Your leaves are delightful today.", [])[0])
        self.assertFalse(LineWriter.validate("#hello tiny plant", [])[0])
        self.assertFalse(LineWriter.validate("I missed you so much today.", ["I missed you so much today."])[0])

    def test_llm_output_validates_targets_and_clamps_supported_ranges(self):
        output = llm_response(intensity=1.7, voice_delivery={"speed": 4, "pitch": 0.1, "volume": 2, "style": "untrusted"},
                              face_animation={"expression": "arbitrary actuator command", "eye_movement": "glitch", "mouth_animation": "speech"})
        validated = validate_llm_payload(output, {"human_1", "plant_1"})
        self.assertEqual(validated["intensity"], 1.0)
        self.assertEqual(validated["voice_delivery"], {"speed": 2.0, "pitch": 0.5, "volume": 1.0, "style": "neutral"})
        self.assertEqual(validated["face_animation"]["expression"], "neutral")
        with self.assertRaises(SchemaError):
            validate_llm_payload(llm_response(targets=["missing_subject"]), {"human_1"})

    def test_plant_mode_uses_structured_visual_condition_and_roasts_all_plants(self):
        writer = LineWriter(load_config(), mock=True, seed=3)
        plant_data = observations()["subjects"][1:]
        vlm = {**observations(), "subjects": plant_data}
        scenario, mode, _ = writer.choose_mode("plant", vlm)
        self.assertEqual(scenario, "plant_seen")
        self.assertEqual(mode, "roast")
        generated = writer.generate("plant", vlm, [])
        self.assertTrue(generated["valid"])
        self.assertTrue(generated["should_speak"])
        self.assertEqual(generated["target_subject_ids"], ["plant_1"])
        self.assertEqual(generated["tts_status"], "not_configured")

    def test_human_personality_uses_validated_observations_but_claims_no_device_action(self):
        writer = LineWriter(load_config(), mock=True, seed=4)
        human = {**observations(), "subjects": observations()["subjects"][:1]}
        response = writer.generate("human", human, [])
        self.assertTrue(response["valid"])
        self.assertEqual(response["target_subject_ids"], ["human_1"])
        self.assertIn("blue jacket", response["speech_text"])
        self.assertEqual(response["tts_status"], "not_configured")
        handover = build_handover(request_id="req-1", observations=human, trigger="human", detection=None,
                                  light=None, recent_lines=[])
        self.assertFalse(handover["available_actions"]["can_offer_candy"])
        self.assertFalse(handover["available_actions"]["tts_connected"])

    def test_loopback_enforcement(self):
        self.assertEqual(local_base_url("http://127.0.0.1:11434/v1/"), "http://127.0.0.1:11434/v1")
        with self.assertRaises(ValueError):
            local_base_url("https://example.com/v1")

    def test_requested_default_models(self):
        config = load_config()
        self.assertEqual(config["models"]["llm"]["name"], "LiquidAI/lfm2.5-1.2b-instruct:latest")
        self.assertIn(config["models"]["vlm"]["name"], ["qwen3-vl:4b", "hf.co/ggml-org/SmolVLM-256M-Instruct-GGUF:Q8_0", "gemma4:e2b-it-qat"])
        self.assertEqual(config["models"]["detector"]["primary_weights"], "yolo26n.pt")

    def test_auto_port_switch_selects_model_endpoint(self):
        config = {"servers": {"ollama": {"base_url": "http://127.0.0.1:11434/v1",
                    "auto_port_switch": True, "candidate_ports": [11434, 11435]}}}
        class Response:
            def __init__(self, payload): self.payload = payload
            def raise_for_status(self): return None
            def json(self): return self.payload
        def fake_get(url, timeout):
            if ":11434/" in url:
                raise httpx.ConnectError("port unavailable", request=httpx.Request("GET", url))
            return Response({"data": [{"id": "requested-model"}]})
        client = LocalChatClient(config, "ollama", model="requested-model")
        with patch("sprout.vision.common.httpx.get", side_effect=fake_get):
            self.assertEqual(client.list_models(), ["requested-model"])
        self.assertEqual(client.base_url, "http://127.0.0.1:11435/v1")

    def test_bright_blob_and_stats(self):
        detector = Detector.__new__(Detector)
        detector.settings = {"bright_threshold": 245, "bright_min_area_ratio": 0.005, "dark_mean_threshold": 60}
        frame = np.zeros((300, 400, 3), dtype=np.uint8)
        frame[100:200, 300:390] = 255
        info = detector.bright_blob(frame)
        self.assertTrue(info["detected"])
        self.assertEqual(info["blob"]["direction"], "right")
        self.assertTrue(info["is_dark"])

    def test_light_detector_finds_small_source_regions(self):
        detector = Detector.__new__(Detector)
        detector.settings = {"light_threshold": 220, "light_min_pixels": 5,
                             "light_min_area_ratio": 0.00002, "dark_mean_threshold": 60}
        frame = np.zeros((120, 200, 3), dtype=np.uint8)
        frame[30:33, 170:173] = 255
        info = detector.bright_blob(frame)
        self.assertTrue(info["detected"])
        self.assertEqual(info["blob"]["direction"], "right")
        self.assertEqual(info["blob"]["peak_brightness"], 255)

    def test_light_can_trigger_on_one_bright_frame(self):
        tracker = TriggerTracker(stable_frames=5, cooldown_seconds=30, stable_frames_by_label={"sun": 1, "plant": 3})
        self.assertEqual(tracker.update({"sun"}, now=1), ["sun"])
        self.assertEqual(tracker.update({"plant"}, now=2), [])
        self.assertEqual(tracker.update({"plant"}, now=3), [])
        self.assertEqual(tracker.update({"plant"}, now=4), ["plant"])

    def test_light_scan_interval_gate(self):
        self.assertEqual(load_config()["detector"]["light_scan_interval_seconds"], 20)
        gate = IntervalGate(20)
        self.assertTrue(gate.due(now=100))
        self.assertFalse(gate.due(now=119.99))
        self.assertTrue(gate.due(now=120))

    def test_detector_can_skip_implicit_light_scan(self):
        detector = Detector.__new__(Detector)
        detector.config = {"models": {"detector": {"classes": [0, 58]}}}
        detector.settings = {"imgsz": 416, "confidence": 0.20, "person_confidence": 0.45,
                             "plant_confidence": 0.22, "max_per_class": 2}
        class Model:
            def predict(self, **kwargs): return [SimpleNamespace(names={}, boxes=[])]
        detector.model = Model()
        detector.bright_blob = lambda _frame: self.fail("light scan should be separately scheduled")
        output = detector.detect(np.zeros((24, 24, 3), dtype=np.uint8), include_light=False)
        self.assertFalse(output["sun"]["detected"])

    def test_custom_prompt_validation_atomic_save_and_reset(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "custom_prompts.yaml"
            saved = save_custom_prompts({"vlm": "  Describe visible light sources as one event.  ", "llm": "Use concise humor."}, path)
            self.assertEqual(saved["vlm"], "Describe visible light sources as one event.")
            self.assertEqual(load_custom_prompts(path), saved)
            with self.assertRaises(ValueError):
                save_custom_prompts({"llm": "x" * (CUSTOM_PROMPT_MAX_CHARS + 1)}, path)
            with self.assertRaises(ValueError):
                save_custom_prompts({"vlm": ["not", "text"]}, path)
            reset_custom_prompts("vlm", path)
            self.assertEqual(load_custom_prompts(path)["vlm"], "")
            self.assertEqual(load_custom_prompts(path)["llm"], "Use concise humor.")

    def test_custom_headers_apply_to_every_request_and_changes_are_immediate(self):
        with tempfile.TemporaryDirectory() as directory:
            prompt_path = Path(directory) / "custom_prompts.yaml"
            save_custom_prompts({"vlm": "VLM OVERRIDE ONE", "llm": "LLM OVERRIDE ONE"}, prompt_path)
            with patch("sprout.vision.common.CUSTOM_PROMPTS_PATH", prompt_path):
                vlm = VLM(load_config(), mock=False)
                vlm_headers = []
                def fake_vlm(prompt, image, *, system_prompt, **kwargs):
                    vlm_headers.append(system_prompt)
                    return json.dumps(observations())
                vlm._chat = fake_vlm
                vlm.analyze("human", Image.new("RGB", (20, 20), "green"))
                save_custom_prompts({"vlm": "VLM OVERRIDE TWO"}, prompt_path)
                vlm.analyze("human", Image.new("RGB", (20, 20), "green"))
                self.assertIn("VLM OVERRIDE ONE", vlm_headers[0])
                self.assertEqual(vlm_headers[1], "VLM OVERRIDE TWO")

                writer = LineWriter(load_config(), mock=False, seed=3)
                llm_headers = []
                def fake_chat(model, messages, **kwargs):
                    llm_headers.append(messages[0]["content"])
                    return json.dumps(llm_response())
                writer.client.chat = fake_chat
                writer.generate("human", observations(), [])
                save_custom_prompts({"llm": "LLM OVERRIDE TWO"}, prompt_path)
                writer.generate("human", observations(), [])
                self.assertIn("LLM OVERRIDE ONE", llm_headers[0])
                self.assertEqual(llm_headers[1], "LLM OVERRIDE TWO")

    def test_default_prompt_files_are_available_and_reset_is_explicit(self):
        defaults = load_prompt_defaults()
        self.assertIn("VISUAL INTELLIGENCE ENGINE", defaults["vlm"])
        self.assertIn("You are SPROUT", defaults["llm"])
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "custom_prompts.yaml"
            save_custom_prompts({"vlm": "CUSTOM HEADER"}, path)
            self.assertEqual(load_active_prompts(path)["vlm"], "CUSTOM HEADER")
            reset_custom_prompts("vlm", path)
            self.assertEqual(load_active_prompts(path)["vlm"], defaults["vlm"])

    def test_vlm_allows_one_corrective_json_request(self):
        vlm = VLM(load_config(), mock=False)
        answers = iter(["not JSON", json.dumps(observations())])
        prompts = []
        def fake_chat(prompt, image, *, system_prompt, **kwargs):
            prompts.append(prompt)
            return next(answers)
        vlm._chat = fake_chat
        result = vlm.analyze("human", Image.new("RGB", (20, 20), "green"))
        self.assertTrue(result["format_ok"])
        self.assertTrue(result["used_repair"])
        self.assertEqual(len(prompts), 2)
        self.assertIn("Correct the same VLM result", prompts[1])

    def test_vlm_invalid_json_stays_invalid_after_one_correction(self):
        vlm = VLM(load_config(), mock=False)
        answers = iter(["bad output", "still bad"])
        calls = []
        vlm._chat = lambda *args, **kwargs: (calls.append(args[0]) or next(answers))
        result = vlm.analyze("plant", Image.new("RGB", (20, 20), "green"))
        self.assertFalse(result["format_ok"])
        self.assertEqual(result["validation_status"], "invalid")
        self.assertTrue(result["used_repair"])
        self.assertEqual(len(calls), 2)

    def test_handover_preserves_multiple_subjects_uncertainty_and_disconnected_actions(self):
        source = validate_vlm_payload(observations())
        handover = build_handover(request_id="test-uuid", observations=source, trigger="human",
            detection={"label": "person", "confidence": 0.8}, light=None,
            recent_lines=["Earlier line"], current_emotion="mischievous", detected_at="2026-11-29T01:00:00")
        self.assertEqual(handover["request_id"], "test-uuid")
        self.assertEqual(len(handover["visual_observations"]["subjects"]), 3)
        self.assertIn("soil moisture cannot be seen", handover["visual_observations"]["subjects"][1]["uncertainties"])
        self.assertEqual(handover["recent_conversation"], ["Earlier line"])
        self.assertFalse(handover["available_actions"]["can_speak"])
        self.assertFalse(handover["available_actions"]["face_animation_connected"])

    def test_invalid_vlm_result_never_reaches_llm(self):
        class FakeDetector:
            def crop(self, frame, box=None): return Image.new("RGB", (32, 32), "green")
        pipeline = Pipeline(load_config(), mock_vlm=True, mock_llm=True, detector=FakeDetector())
        pipeline.vlm.analyze = lambda *args, **kwargs: {"format_ok": False, "validation_status": "invalid",
            "validation_error": "bad schema", "raw_text": "bad", "request": {}}
        calls = []
        pipeline.llm.generate = lambda *args, **kwargs: calls.append(args) or {}
        result = pipeline.process_event(image_path="camera", frame=np.zeros((32, 32, 3), dtype=np.uint8),
                                       trigger="human", box=None)
        self.assertIsNone(result["llm"])
        self.assertEqual(calls, [])
        self.assertEqual(result["pipeline_debug"]["llm_validation_status"], "not_run")
        self.assertIn("LLM was not called", result["error"])

    def test_llm_invalid_json_is_not_replaced_by_fallback_and_corrects_once(self):
        writer = LineWriter(load_config(), mock=False, seed=9)
        calls = []
        writer.client.chat = lambda model, messages, **kwargs: (calls.append(messages) or "not JSON")
        result = writer.generate("human", observations(), [])
        self.assertFalse(result["valid"])
        self.assertFalse(result["used_fallback"])
        self.assertEqual(len(calls), 2)
        self.assertEqual(result["line"], "")

    def test_llm_no_subjects_can_return_valid_no_response(self):
        empty = {**observations(), "subjects": []}
        writer = LineWriter(load_config(), mock=True, seed=4)
        result = writer.generate("human", empty, [])
        self.assertTrue(result["valid"])
        self.assertFalse(result["should_speak"])
        self.assertEqual(result["interaction_type"], "no_response")
        self.assertEqual(result["line"], "")

    def test_plant_confidence_is_lower_than_person_confidence(self):
        class Scalar:
            def __init__(self, value): self.value = value
            def item(self): return self.value
            def tolist(self): return self.value
        class Box:
            def __init__(self, class_id, confidence):
                self.cls = Scalar(class_id); self.conf = Scalar(confidence); self.xyxy = [Scalar([1, 2, 10, 12])]
        class Model:
            def predict(self, **kwargs):
                self.kwargs = kwargs
                return [SimpleNamespace(names={0: "person", 58: "potted plant"}, boxes=[Box(58, 0.25), Box(0, 0.30), Box(0, 0.60)])]
        detector = Detector.__new__(Detector)
        detector.config = {"models": {"detector": {"classes": [0, 58]}}}
        detector.settings = {"imgsz": 416, "confidence": 0.20, "person_confidence": 0.45, "plant_confidence": 0.22, "max_per_class": 2}
        detector.model = Model()
        detector.bright_blob = lambda _frame: {"detected": False, "blob": None}
        result = detector.detect(np.zeros((24, 24, 3), dtype=np.uint8))
        self.assertEqual(detector.model.kwargs["conf"], 0.20)
        self.assertEqual(detector.model.kwargs["imgsz"], 416)
        self.assertEqual([item["class_id"] for item in result["detections"]], [0, 58])
        self.assertEqual([item["confidence"] for item in result["detections"]], [0.60, 0.25])

    def test_tracker_stability_and_priority(self):
        tracker = TriggerTracker(stable_frames=2, cooldown_seconds=30)
        self.assertEqual(tracker.update({"human", "plant", "sun"}, now=1), [])
        fired = tracker.update({"human", "plant", "sun"}, now=2)
        self.assertEqual(fired, ["human"])
        tracker.acknowledge("human", now=2)
        self.assertEqual(tracker.update({"human", "plant", "sun"}, now=3), ["plant"])

    def test_flags_work_before_and_after_command(self):
        before = make_parser().parse_args(["--mock-vlm", "single", "image.jpg"])
        after = make_parser().parse_args(["single", "image.jpg", "--mock-vlm"])
        self.assertTrue(before.mock_vlm)
        self.assertTrue(after.mock_vlm)

    def test_crop_longest_side_is_448(self):
        detector = Detector.__new__(Detector)
        detector.settings = {"crop_max_side": 448, "crop_padding": 0.10}
        crop = detector.crop(np.zeros((200, 320, 3), dtype=np.uint8))
        self.assertEqual(max(crop.size), 448)


if __name__ == "__main__":
    unittest.main()
