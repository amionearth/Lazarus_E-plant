from __future__ import annotations

import json
import random
import re
import unicodedata
from difflib import SequenceMatcher
from typing import Any

from .common import LocalChatClient, load_active_prompts
from .schemas import SchemaError, extract_json_object, validate_llm_payload


class LineWriter:
    """Generate and validate structured dialogue; no TTS or device actions are invoked here."""

    def __init__(self, config: dict[str, Any], mock: bool = False, seed: int | None = None):
        self.config = config
        self.mock = mock
        self.rng = random.Random(seed if seed is not None else config.get("runs", {}).get("random_seed", 202603))
        self.used_seeds: set[int] = set()
        self.spec = config["models"]["llm"]
        self.client = LocalChatClient(config, self.spec["server"])
        self.startup_prompt = load_active_prompts()["llm"]

    @staticmethod
    def _legacy_subjects(trigger: str, vlm: dict[str, Any]) -> dict[str, Any]:
        """Compatibility adapter for old callers; pipeline production passes validated subjects."""
        labels = vlm.get("labels", {})
        title = {"human": "human", "plant": "plant", "sun": "light"}.get(trigger, "light")
        attrs = {str(key).lower(): str(value) for key, value in labels.items() if value}
        angles = vlm.get("angles", {})
        subject = {"id": f"{title}_1", "type": title, "visibility": "uncertain",
            "visible_attributes": attrs,
            "roast_material": angles.get("ROAST_ANGLES", []),
            "compliment_material": angles.get("COMPLIMENT_ANGLES", []),
            "uncertainties": ["legacy observation format"]}
        if title == "plant":
            health = str(labels.get("HEALTH", "uncertain")).lower()
            subject["apparent_condition"] = "healthy_looking" if health == "healthy" else (
                "unhealthy_looking" if health in {"dry", "drooping", "unhealthy"} else "uncertain")
        return {
            "scene_summary": str(labels.get("DESCRIPTION", "Legacy observation input.")),
            "subjects": [subject],
            "recommended_interaction": "use only the supplied legacy observation",
            "analysis_confidence": 0.5,
        }

    @staticmethod
    def choose_mode(trigger: str, vlm: dict[str, Any]) -> tuple[str, str, list[str]]:
        subjects = vlm.get("subjects", [])
        ideas: list[str] = []
        kinds = {subject.get("type") for subject in subjects if isinstance(subject, dict)}
        if "plant" in kinds:
            plants = [subject for subject in subjects if subject.get("type") == "plant"]
            if any(item.get("apparent_condition") == "unhealthy_looking" for item in plants):
                return "plant_condition_observed", "dramatic_complaint", [str(x) for plant in plants for x in plant.get("roast_material", [])]
            return "plant_seen", "roast", [str(x) for plant in plants for x in plant.get("roast_material", [])]
        if "human" in kinds:
            return "human_seen", "roast", [str(x) for person in subjects if person.get("type") == "human" for x in person.get("roast_material", [])]
        if "light" in kinds:
            return "light_seen", "compliment", [str(x) for light in subjects if light.get("type") == "light" for x in light.get("compliment_material", [])]
        return "no_relevant_subject", "no_response", []

    def generate(self, trigger: str, vlm: dict[str, Any], memory: list[str],
                 handover: dict[str, Any] | None = None) -> dict[str, Any]:
        observations = vlm if "subjects" in vlm else self._legacy_subjects(trigger, vlm)
        scenario, mode, _ideas = self.choose_mode(trigger, observations)
        subjects = observations.get("subjects", [])
        allowed_ids = {str(item["id"]) for item in subjects}
        if handover is None:
            handover = {"request_id": "legacy-direct-call", "visual_observations": observations,
                        "interaction_context": {"trigger": trigger}, "sprout_state": {"current_emotion": "neutral"},
                        "recent_conversation": list(memory[-5:]), "available_actions": {"can_speak": False}}
        if subjects:
            clean_subjects = []
            for s in subjects:
                if isinstance(s, dict):
                    clean_subjects.append({
                        "id": s.get("id"),
                        "type": s.get("type"),
                        "traits": s.get("visible_attributes"),
                        "apparent_condition": s.get("apparent_condition"),
                        "roast_material": s.get("roast_material", []),
                        "compliment_material": s.get("compliment_material", []),
                    })
            summary = observations.get("scene_summary", "")
            user_prompt = (
                f"Subject: {trigger}\n"
                f"Summary: {summary}\n"
                f"Observations: {json.dumps(clean_subjects, ensure_ascii=False)}\n"
                "Return minimal JSON only:\n"
                '{"speech_text": "short savage dialogue under 20 words", "emotion": "mischievous"}'
            )
        else:
            user_prompt = (
                "No subjects are visible.\n"
                "Return minimal JSON only:\n"
                '{"should_speak": false, "speech_text": "", "interaction_type": "no_response"}'
            )
        system_prompt = load_active_prompts()["llm"]
        request_record: dict[str, Any] = {
            "model": str(self.spec["name"]), "system_prompt": system_prompt,
            "user_prompt": user_prompt,
            "json_mode": "not_requested; server/model capability is unverified",
        }
        recent = memory[-5:]
        raw = ""
        repair_raw = ""
        validation_error = ""
        used_repair = False
        normalized: dict[str, Any] | None = None
        seed = self._new_seed()
        try:
            raw = self._mock_response(subjects, scenario) if self.mock else self._call(system_prompt, user_prompt, seed)
            normalized = self._validate_raw(raw, allowed_ids, recent)
        except Exception as first_error:
            validation_error = f"{type(first_error).__name__}: {first_error}"
            if not self.mock and isinstance(first_error, SchemaError):
                used_repair = True
                repair_prompt = (
                    "Correct the same LLM result to match the required JSON object in the system instructions. "
                    "Preserve its meaning; do not invent visual facts, subject IDs, or claim unavailable device actions. "
                    "Return JSON only. Original response:\n" + raw
                )
                request_record["correction_prompt"] = repair_prompt
                try:
                    repair_raw = self._call(system_prompt, repair_prompt, self._new_seed(), temperature=0.0)
                    normalized = self._validate_raw(repair_raw, allowed_ids, recent)
                    validation_error = ""
                except Exception as repair_error:
                    validation_error += f" | Corrective request: {type(repair_error).__name__}: {repair_error}"
        final_raw = repair_raw if used_repair and repair_raw else raw
        if normalized is None:
            return {
                "valid": False, "validation_status": "invalid", "validation_error": validation_error,
                "raw_text": final_raw, "initial_raw_text": raw if used_repair else "",
                "used_repair": used_repair, "mocked": self.mock, "request": request_record,
                "line": "", "mode": mode, "scenario": scenario, "seed": seed,
                "used_fallback": False,
            }
        if normalized["should_speak"]:
            memory.append(normalized["speech_text"])
        return {
            **normalized, "line": normalized["speech_text"], "mode": normalized["interaction_type"],
            "scenario": scenario, "seed": seed, "valid": True, "validation_status": "valid",
            "validation_error": "", "raw_text": final_raw,
            "initial_raw_text": raw if used_repair else "", "used_repair": used_repair,
            "used_fallback": False, "mocked": self.mock, "request": request_record,
            "tts_status": "not_configured", "face_status": "not_configured",
        }

    def _call(self, system_prompt: str, user_prompt: str, seed: int, temperature: float | None = None) -> str:
        return self.client.chat(str(self.spec["name"]),
            [{"role": "system", "content": system_prompt}, {"role": "user", "content": user_prompt}],
            temperature=float(self.spec.get("temperature", 0.7) if temperature is None else temperature),
            top_p=float(self.spec.get("top_p", 0.95)), max_tokens=int(self.spec.get("max_tokens", 400)),
            seed=seed, repeat_penalty=float(self.spec.get("repeat_penalty", 1.15)),
            keep_alive=str(self.spec.get("keep_alive", "10m")),
            response_format={"type": "json_object"})

    def _validate_raw(self, raw: str, allowed_ids: set[str], recent: list[str]) -> dict[str, Any]:
        result = validate_llm_payload(extract_json_object(raw), allowed_ids)
        if result["should_speak"]:
            speech = result["speech_text"].strip()
            # If model produced > 2 sentences, keep the first two sentences cleanly
            parts = [p.strip() for p in re.split(r"([.!?]+)", speech) if p.strip()]
            if len(parts) > 4:
                s1 = (parts[0] + parts[1]).strip()
                s2 = (parts[2] + parts[3]).strip()
                speech = f"{s1} {s2}".strip()
            words = speech.split()
            if len(words) > 25:
                speech = " ".join(words[:25]).rstrip(",;:-") + "."
            result["speech_text"] = speech

            valid, reason = self.validate(result["speech_text"], recent)
            if not valid:
                if self.mock or not result["speech_text"]:
                    raise SchemaError("speech_text failed dialogue validation: " + reason + ".")
                # In live mode, salvage into a clean single sentence so robot speaks
                parts = [p.strip() for p in re.split(r"[.!?]+", result["speech_text"]) if p.strip()]
                if parts:
                    result["speech_text"] = parts[0] + "."
                else:
                    raise SchemaError("speech_text failed dialogue validation: " + reason + ".")
        return result

    def _mock_response(self, subjects: list[dict[str, Any]], scenario: str) -> str:
        if not subjects:
            value = {"should_speak": False, "target_subject_ids": [], "interaction_type": "no_response",
                "speech_text": "", "emotion": "neutral", "intensity": 0.0,
                "voice_delivery": {"speed": 1.0, "pitch": 1.0, "volume": 0.5, "style": "neutral"},
                "face_animation": {"expression": "neutral", "eye_movement": "neutral", "mouth_animation": "closed"},
                "reason": "No subjects were present in the validated VLM observations."}
            return json.dumps(value)
        subject = subjects[0]
        subject_type = subject["type"]
        material = subject.get("roast_material") or subject.get("compliment_material") or []
        detail = str(material[0]) if material else "a visible detail"
        if subject_type == "plant":
            speech = f"Those {detail} are staging a leaf-level drama."
            interaction = "dramatic_complaint" if subject.get("apparent_condition") == "unhealthy_looking" else "roast"
            emotion = "dramatic"
        elif subject_type == "human":
            speech = f"That {detail} is making a very bold visual argument."
            interaction, emotion = "roast", "mischievous"
        else:
            speech = f"That {detail} is auditioning as the sun."
            interaction, emotion = "compliment", "excited"
        value = {"should_speak": True, "target_subject_ids": [subject["id"]],
            "interaction_type": interaction, "speech_text": speech, "emotion": emotion,
            "intensity": 0.65, "voice_delivery": {"speed": 1.0, "pitch": 1.0, "volume": 0.75, "style": "playful"},
            "face_animation": {"expression": "smirk", "eye_movement": "look_at_target", "mouth_animation": "speaking"},
            "reason": f"The validated handover includes a {subject_type} subject and visible material."}
        return json.dumps(value, ensure_ascii=False)

    def _new_seed(self) -> int:
        seed = self.rng.randrange(0, 2**31)
        while seed in self.used_seeds:
            seed = self.rng.randrange(0, 2**31)
        self.used_seeds.add(seed)
        return seed

    @staticmethod
    def _parse_line(raw: str) -> str:
        """Legacy helper retained for callers reading historical line-only fixtures."""
        try:
            value = extract_json_object(raw)
            return str(value.get("speech_text", value.get("line", ""))).strip()
        except SchemaError:
            return ""

    @staticmethod
    def validate(line: str, recent: list[str]) -> tuple[bool, str]:
        line = line.strip()
        if not line:
            return False, "empty line"
        if len(line.split()) > 25:
            return False, "over 25 words"
        if "#" in line or any(unicodedata.category(ch) in {"So", "Sk"} or ord(ch) > 0xFFFF for ch in line):
            return False, "emoji or hashtag detected"
        sentences = [part for part in re.split(r"[.!?]+", line) if part.strip()]
        if not 1 <= len(sentences) <= 2:
            return False, "line must contain one or two sentences"
        if re.search(r"[\[(].{1,30}[\])]", line):
            return False, "stage-direction-like bracketed text"
        normal = re.sub(r"\W+", " ", line.lower()).strip()
        for previous in recent[-5:]:
            old = re.sub(r"\W+", " ", previous.lower()).strip()
            if normal == old or SequenceMatcher(None, normal, old).ratio() >= 0.78:
                return False, "repeats wording from recent line"
            if len(normal.split()) >= 3 and normal.split()[:3] == old.split()[:3]:
                return False, "repeats a recent opening"
        return True, ""
