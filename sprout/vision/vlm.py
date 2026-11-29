from __future__ import annotations

import json
import re
from typing import Any

from PIL import Image

from .common import LocalChatClient, image_data_uri, load_active_prompts
from .schemas import SchemaError, extract_json_object, normalize_vlm_payload, validate_vlm_payload

TRIGGERS = {"plant", "human", "sun"}


def parse_labelled(raw: str, trigger: str) -> dict[str, Any]:
    """Legacy parser retained for old reports; production inference uses JSON only."""
    required = {
        "plant": ["DESCRIPTION", "WHAT_IT_IS", "HEALTH", "ROAST_ANGLES", "COMPLIMENT_ANGLES"],
        "human": ["DESCRIPTION", "NOTABLE", "ROAST_ANGLES", "COMPLIMENT_ANGLES"],
        "sun": ["DESCRIPTION", "STRENGTH", "DIRECTION", "EXCITEMENT_ANGLES"],
    }
    if trigger not in required:
        raise ValueError(f"Unsupported trigger: {trigger}")
    labels: dict[str, str] = {}
    for label in required[trigger]:
        match = re.search(rf"^\s*\**\s*{re.escape(label)}\s*\**\s*:\s*\**\s*(.*?)\s*\**\s*$", raw, re.I | re.M)
        if match and match.group(1).strip():
            labels[label] = match.group(1).strip()
    missing = [label for label in required[trigger] if not labels.get(label)]
    angles = {key: [part.strip() for part in labels.get(key, "").split(";") if part.strip()]
              for key in ("ROAST_ANGLES", "COMPLIMENT_ANGLES", "EXCITEMENT_ANGLES")}
    return {"labels": labels, "angles": angles, "format_ok": not missing, "labels_missing": missing, "raw_text": raw}


class VLM:
    def __init__(self, config: dict[str, Any], mock: bool = False):
        self.config = config
        self.mock = mock
        self.spec = config["models"]["vlm"]
        self.client = LocalChatClient(config, self.spec["server"])
        self.startup_prompt = load_active_prompts()["vlm"]

    def _chat(self, prompt: str, image: Image.Image | None = None, *, system_prompt: str,
              temperature: float | None = None, max_tokens: int | None = None) -> str:
        content: list[dict[str, Any]] = [{"type": "text", "text": prompt}]
        if image is not None:
            content.append({"type": "image_url", "image_url": {"url": image_data_uri(image)}})
        messages = [{"role": "system", "content": system_prompt}, {"role": "user", "content": content}]
        return self.client.chat(str(self.spec["name"]), messages,
            temperature=float(self.spec.get("temperature", 0.0) if temperature is None else temperature),
            max_tokens=int(self.spec.get("max_tokens", 700) if max_tokens is None else max_tokens),
            keep_alive=self.spec.get("keep_alive", "10m"),
            response_format={"type": "json_object"})

    def analyze(self, trigger: str, image: Image.Image) -> dict[str, Any]:
        if trigger not in TRIGGERS:
            raise ValueError(f"Unsupported trigger: {trigger}")
        system_prompt = load_active_prompts()["vlm"]
        user_prompt = (
            "Analyze the actual attached camera image. The detector's event hint is " + json.dumps(trigger) + ". "
            "Inspect the complete image, identify every clearly visible human and plant separately, and include a light subject only when the bright-light event is visually relevant. "
            "Return the required VLM JSON object only. The detector hint is not proof of any visual attribute."
        )
        request_record: dict[str, Any] = {
            "model": str(self.spec["name"]), "system_prompt": system_prompt,
            "user_prompt": user_prompt, "image_attached": image is not None,
            "json_mode": "requested; json_object format enabled",
        }
        initial_raw = ""
        try:
            initial_raw = self._mock_response(trigger) if self.mock else self._chat(user_prompt, image, system_prompt=system_prompt)
            parsed = self._validate_raw(initial_raw, trigger)
            used_repair = False
            repair_raw = ""
            error_text = ""
        except Exception as first_error:
            used_repair = False
            repair_raw = ""
            parsed = None
            error_text = f"{type(first_error).__name__}: {first_error}"
            if not self.mock and isinstance(first_error, SchemaError):
                used_repair = True
                repair_prompt = (
                    "Correct the same VLM result into one valid JSON object matching the required schema in the system prompt. "
                    "Do not analyze a different image, invent any visual observation, or fill missing evidence with guesses. "
                    "Preserve uncertainty; use empty arrays or uncertain values where evidence is missing. Return JSON only.\n"
                    "Original model output follows:\n" + initial_raw
                )
                request_record["correction_prompt"] = repair_prompt
                try:
                    repair_raw = self._chat(repair_prompt, image, system_prompt=system_prompt, temperature=0.0)
                    parsed = self._validate_raw(repair_raw, trigger)
                    error_text = ""
                except Exception as repair_error:
                    error_text = f"Initial output: {error_text} | Corrective request: {type(repair_error).__name__}: {repair_error}"
        final_raw = repair_raw if used_repair and repair_raw else initial_raw
        if parsed is None:
            return {
                "format_ok": False, "validation_status": "invalid", "validation_error": error_text,
                "raw_text": final_raw, "initial_raw_text": initial_raw,
                "used_repair": used_repair, "mocked": self.mock, "request": request_record,
                "used_fallback": False,
            }
        return {
            **parsed, "format_ok": True, "validation_status": "valid", "validation_error": "",
            "raw_text": final_raw, "initial_raw_text": initial_raw if used_repair else "",
            "used_repair": used_repair, "mocked": self.mock, "request": request_record,
            "used_fallback": False,
        }

    @staticmethod
    def _validate_raw(raw: str, trigger: str = "") -> dict[str, Any]:
        data = extract_json_object(raw)
        normalized = normalize_vlm_payload(data, trigger)
        return validate_vlm_payload(normalized)

    @staticmethod
    def _mock_response(trigger: str) -> str:
        examples = {
            "plant": {
                "scene_summary": "A small green houseplant in a pot with slightly drooping leaves.",
                "subjects": [{"id": "plant_1", "type": "plant", "visibility": "clear",
                    "visible_attributes": {"leaf_colour": "green", "leaf_shape": "small leaves", "structure": "slightly drooping"},
                    "apparent_condition": "uncertain", "roast_material": ["slightly drooping leaves"],
                    "compliment_material": ["green leaves"], "uncertainties": ["soil moisture is not visible"]}],
                "recommended_interaction": "playfully address the plant and preserve uncertainty",
                "analysis_confidence": 0.74,
            },
            "human": {
                "scene_summary": "One person in a blue jacket holding a mug.",
                "subjects": [{"id": "human_1", "type": "human", "visibility": "clear",
                    "visible_attributes": {"clothing": "blue jacket", "pose": "holding a mug"},
                    "roast_material": ["blue jacket and mug combination"],
                    "compliment_material": ["blue jacket"], "uncertainties": []}],
                "recommended_interaction": "make a brief playful observation based on visible clothing",
                "analysis_confidence": 0.8,
            },
            "sun": {
                "scene_summary": "A bright light source is visible near the right side of the image.",
                "subjects": [{"id": "light_1", "type": "light", "visibility": "clear",
                    "visible_attributes": {"brightness": "bright", "position": "right side"},
                    "roast_material": [], "compliment_material": ["bright light in the scene"], "uncertainties": ["source identity is uncertain"]}],
                "recommended_interaction": "react playfully to the bright light without claiming its identity",
                "analysis_confidence": 0.61,
            },
        }
        return json.dumps(examples[trigger], ensure_ascii=False)
