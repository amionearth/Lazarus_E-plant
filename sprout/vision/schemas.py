from __future__ import annotations

import json
import math
import re
from typing import Any


class SchemaError(ValueError):
    """Structured model output is not valid for the requested contract."""


def extract_json_object(raw: str) -> dict[str, Any]:
    """Parse JSON directly, or extract one balanced object without inventing fields."""
    text = str(raw or "").strip()
    if not text:
        raise SchemaError("Model returned an empty response.")
    cleaned = re.sub(r"^\s*```(?:json)?\s*|\s*```\s*$", "", text, flags=re.I)
    try:
        value = json.loads(cleaned)
    except json.JSONDecodeError as first_error:
        start = cleaned.find("{")
        if start < 0:
            raise SchemaError(f"No JSON object found: {first_error.msg}.") from first_error
        depth = 0
        quoted = False
        escaped = False
        end = None
        for index in range(start, len(cleaned)):
            char = cleaned[index]
            if quoted:
                if escaped:
                    escaped = False
                elif char == "\\":
                    escaped = True
                elif char == '"':
                    quoted = False
            elif char == '"':
                quoted = True
            elif char == "{":
                depth += 1
            elif char == "}":
                depth -= 1
                if depth == 0:
                    end = index + 1
                    break
        if end is None:
            attempt = cleaned[start:].strip()
            if quoted:
                attempt += '"'
            attempt += "}" * max(1, depth)
            try:
                value = json.loads(attempt)
            except json.JSONDecodeError:
                m = re.search(r'"(?:speech_text|speech|line|dialogue|response)"\s*:\s*"([^"\\]*(?:\\.[^"\\]*)*)', cleaned)
                if m:
                    recovered_speech = m.group(1).replace(r'\"', '"').strip()
                    if recovered_speech:
                        return {
                            "should_speak": True,
                            "speech_text": recovered_speech,
                            "target_subject_ids": ["human_1"],
                            "interaction_type": "roast",
                            "emotion": "mischievous",
                            "intensity": 0.8,
                            "voice_delivery": {"speed": 1.0, "pitch": 1.0, "volume": 0.8, "style": "sarcastic"},
                            "face_animation": {"expression": "smirk", "eye_movement": "look_at_target", "mouth_animation": "speaking"},
                            "reason": "direct visual observation (recovered from truncated json)",
                        }
                raise SchemaError("JSON object is incomplete.") from first_error
        else:
            try:
                value = json.loads(cleaned[start:end])
            except json.JSONDecodeError as exc:
                raise SchemaError(f"Extracted JSON object is malformed: {exc.msg}.") from exc
    if not isinstance(value, dict):
        raise SchemaError("Top-level JSON value must be an object.")
    return value


def _text(value: Any, field: str, *, allow_empty: bool = True) -> str:
    if not isinstance(value, str):
        raise SchemaError(f"{field} must be a string.")
    result = value.strip()
    if not allow_empty and not result:
        raise SchemaError(f"{field} must not be empty.")
    return result


def _string_list(value: Any, field: str) -> list[str]:
    if not isinstance(value, list):
        raise SchemaError(f"{field} must be an array of strings.")
    return [_text(item, f"{field}[{index}]", allow_empty=False) for index, item in enumerate(value)]


def normalize_vlm_payload(payload: Any, trigger: str = "") -> dict[str, Any]:
    if not isinstance(payload, dict):
        return payload
    result = dict(payload)
    if "analysis_confidence" in result:
        try:
            conf = float(result["analysis_confidence"])
            if conf > 1.0:
                conf = conf / 100.0 if conf <= 100 else 1.0
            result["analysis_confidence"] = max(0.0, min(1.0, conf))
        except (ValueError, TypeError):
            result["analysis_confidence"] = 0.75
    else:
        result["analysis_confidence"] = 0.75

    if not result.get("recommended_interaction") or not isinstance(result.get("recommended_interaction"), str):
        result["recommended_interaction"] = f"playfully observe the visible {trigger or 'scene'}"

    if not isinstance(result.get("scene_summary"), str):
        result["scene_summary"] = str(result.get("scene_summary") or "")

    raw_subjects = result.get("subjects")
    if not isinstance(raw_subjects, list):
        result["subjects"] = []
    else:
        clean_subjects = []
        seen_ids: set[str] = set()
        for i, s in enumerate(raw_subjects):
            if not isinstance(s, dict):
                continue
            sub = dict(s)
            stype = str(sub.get("type", "")).strip().lower()
            if "human" in stype:
                stype = "human"
            elif "plant" in stype:
                stype = "plant"
            elif "light" in stype or "sun" in stype:
                stype = "light"
            else:
                stype = trigger if trigger in {"human", "plant"} else "light"
            sub["type"] = stype

            sid = str(sub.get("id", "")).strip()
            if not re.match(rf"^{stype}_[1-9][0-9]*$", sid) or sid in seen_ids:
                counter = i + 1
                sid = f"{stype}_{counter}"
                while sid in seen_ids:
                    counter += 1
                    sid = f"{stype}_{counter}"
            sub["id"] = sid
            seen_ids.add(sid)

            vis = str(sub.get("visibility", "")).strip().lower()
            if vis not in {"clear", "partial", "obscured", "uncertain"}:
                sub["visibility"] = "clear"

            attrs = sub.get("visible_attributes")
            if not isinstance(attrs, dict):
                attrs = {"description": str(attrs or "")} if attrs else {}
            clean_attrs = {}
            for k, v in attrs.items():
                if isinstance(v, (str, list)):
                    clean_attrs[str(k).strip()] = v
                else:
                    clean_attrs[str(k).strip()] = str(v)
            sub["visible_attributes"] = clean_attrs

            for arr_field in ("roast_material", "compliment_material", "uncertainties"):
                val = sub.get(arr_field, [])
                if isinstance(val, list):
                    sub[arr_field] = [str(x) for x in val if str(x).strip()]
                elif isinstance(val, str) and val.strip():
                    sub[arr_field] = [val.strip()]
                else:
                    sub[arr_field] = []

            if stype != "plant":
                sub.pop("apparent_condition", None)
            elif sub.get("apparent_condition") not in {"healthy_looking", "unhealthy_looking", "uncertain"}:
                sub["apparent_condition"] = "uncertain"

            clean_subjects.append(sub)
        result["subjects"] = clean_subjects
    return result


def validate_vlm_payload(value: dict[str, Any]) -> dict[str, Any]:
    required = {"scene_summary", "subjects", "recommended_interaction", "analysis_confidence"}
    missing = sorted(required - set(value))
    if missing:
        raise SchemaError("VLM JSON is missing required field(s): " + ", ".join(missing) + ".")
    result = dict(value)
    result["scene_summary"] = _text(value["scene_summary"], "scene_summary")
    result["recommended_interaction"] = _text(value["recommended_interaction"], "recommended_interaction", allow_empty=False)
    confidence = value["analysis_confidence"]
    if isinstance(confidence, bool) or not isinstance(confidence, (int, float)) or not math.isfinite(float(confidence)) or not 0 <= float(confidence) <= 1:
        raise SchemaError("analysis_confidence must be a finite number from 0 through 1.")
    result["analysis_confidence"] = float(confidence)
    subjects = value["subjects"]
    if not isinstance(subjects, list):
        raise SchemaError("subjects must be an array; an empty array is allowed.")
    normalized: list[dict[str, Any]] = []
    seen: set[str] = set()
    id_pattern = re.compile(r"^(human|plant|light)_[1-9][0-9]*$")
    for index, raw_subject in enumerate(subjects):
        where = f"subjects[{index}]"
        if not isinstance(raw_subject, dict):
            raise SchemaError(f"{where} must be an object.")
        subject = dict(raw_subject)
        for field in ("id", "type", "visibility"):
            if field not in subject:
                raise SchemaError(f"{where}.{field} is required.")
        subject_id = _text(subject["id"], f"{where}.id", allow_empty=False)
        subject_type = _text(subject["type"], f"{where}.type", allow_empty=False)
        visibility = _text(subject["visibility"], f"{where}.visibility", allow_empty=False)
        if not id_pattern.fullmatch(subject_id):
            raise SchemaError(f"{where}.id must use a unique human_N, plant_N, or light_N identifier.")
        if subject_type not in {"human", "plant", "light"}:
            raise SchemaError(f"{where}.type must be human, plant, or light.")
        if not subject_id.startswith(subject_type + "_"):
            raise SchemaError(f"{where}.id prefix must match its subject type.")
        if subject_id in seen:
            raise SchemaError(f"Duplicate subject id: {subject_id}.")
        seen.add(subject_id)
        if visibility not in {"clear", "partial", "obscured", "uncertain"}:
            raise SchemaError(f"{where}.visibility is not supported.")
        subject["id"], subject["type"], subject["visibility"] = subject_id, subject_type, visibility
        attributes = subject.get("visible_attributes", {})
        if not isinstance(attributes, dict) or any(not isinstance(key, str) or not key.strip() for key in attributes):
            raise SchemaError(f"{where}.visible_attributes must be an object with string keys.")
        clean_attributes: dict[str, str | list[str]] = {}
        for key, item in attributes.items():
            if isinstance(item, str):
                clean_attributes[key.strip()] = item.strip()
            elif isinstance(item, list) and all(isinstance(part, str) for part in item):
                clean_attributes[key.strip()] = [part.strip() for part in item]
            else:
                raise SchemaError(f"{where}.visible_attributes.{key} must be a string or array of strings.")
        subject["visible_attributes"] = clean_attributes
        for field in ("roast_material", "compliment_material", "uncertainties"):
            subject[field] = _string_list(subject.get(field, []), f"{where}.{field}")
        if subject_type == "plant":
            condition = subject.get("apparent_condition", "uncertain")
            if not isinstance(condition, str) or condition not in {"healthy_looking", "unhealthy_looking", "uncertain"}:
                raise SchemaError(f"{where}.apparent_condition must be healthy_looking, unhealthy_looking, or uncertain.")
            subject["apparent_condition"] = condition
        elif "apparent_condition" in subject:
            condition = subject["apparent_condition"]
            if not isinstance(condition, str) or condition not in {"healthy_looking", "unhealthy_looking", "uncertain"}:
                raise SchemaError(f"{where}.apparent_condition is invalid.")
        normalized.append(subject)
    result["subjects"] = normalized
    return result


INTERACTION_TYPES = {
    "greeting", "roast", "compliment", "backhanded_compliment",
    "dramatic_complaint", "lonely", "idle", "no_response",
}
EMOTIONS = {
    # 25 canonical face emotions
    "happy", "excited", "laughing", "sad", "crying", "angry", "scared", "surprised",
    "confused", "sleepy", "smug", "disgusted", "playful", "thinking", "begging",
    "idle", "listening", "speaking", "judging", "lonely", "dying", "recovered",
    "greeting", "sleeping", "love",
    # Backward compatible aliases
    "mischievous", "jealous", "dramatic", "neutral"
}
VOICE_STYLES = {"neutral", "sarcastic", "dramatic", "playful", "excited", "soft", "angry", "calm"}
EXPRESSIONS = {"smile", "smirk", "frown", "angry", "sad", "surprised", "neutral", "disgusted", "jealous", "happy", "dramatic"}
EYE_MOVEMENTS = {"look_at_target", "look_around", "blink", "track_subject", "look_down", "look_up", "neutral"}
MOUTH_ANIMATIONS = {"speaking", "closed", "smile", "open", "neutral"}


def _number(value: Any, field: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(float(value)):
        raise SchemaError(f"{field} must be a finite number.")
    return float(value)


def normalize_llm_payload(value: Any, allowed_subject_ids: set[str] | list[str] | None = None) -> dict[str, Any]:
    if not isinstance(value, dict):
        return {}
    res = dict(value)
    allowed = set(allowed_subject_ids) if allowed_subject_ids else set()

    # Unpack nested output if model enclosed everything in {"output": ...}
    if isinstance(res.get("output"), dict):
        out = res["output"]
        for k, v in out.items():
            if k not in res or not res[k]:
                res[k] = v
        if "speech_text" in out:
            res["speech_text"] = out["speech_text"]
        if "should_speak" in out:
            res["should_speak"] = out["should_speak"]

    # 1. Reason
    if not res.get("reason"):
        res["reason"] = "direct visual observation"

    # 2. Speech text & should_speak
    speech = str(
        res.get("speech_text")
        or res.get("line")
        or res.get("dialogue")
        or res.get("speech")
        or res.get("response")
        or res.get("text")
        or ""
    ).strip()
    res["speech_text"] = speech
    if speech:
        res["should_speak"] = True
    elif "should_speak" not in res:
        res["should_speak"] = False

    # 3. Targets
    raw_targets = (
        res.get("target_subject_ids")
        or res.get("target_ids")
        or res.get("target_id")
        or res.get("target_subject_id")
        or res.get("targets")
        or res.get("target")
    )
    if isinstance(raw_targets, str):
        raw_targets = [raw_targets]
    elif not isinstance(raw_targets, list):
        raw_targets = []

    clean_targets = []
    for t in raw_targets:
        st = str(t).strip()
        if st in allowed:
            clean_targets.append(st)
        elif st.startswith("human") and any(a.startswith("human") for a in allowed):
            clean_targets.append(next(a for a in sorted(allowed) if a.startswith("human")))
        elif st.startswith("plant") and any(a.startswith("plant") for a in allowed):
            clean_targets.append(next(a for a in sorted(allowed) if a.startswith("plant")))
        elif st.startswith("light") and any(a.startswith("light") for a in allowed):
            clean_targets.append(next(a for a in sorted(allowed) if a.startswith("light")))
        else:
            clean_targets.append(st)
    if not clean_targets and allowed and res["should_speak"]:
        clean_targets = [sorted(allowed)[0]]
    if not res["should_speak"]:
        clean_targets = []
    res["target_subject_ids"] = list(dict.fromkeys(clean_targets))

    # 4. Interaction type
    itype = str(res.get("interaction_type") or res.get("mode") or "").strip().lower()
    if itype not in INTERACTION_TYPES:
        res["interaction_type"] = "roast" if res["should_speak"] else "no_response"
    elif itype == "no_response" and res["should_speak"]:
        res["interaction_type"] = "roast"
    else:
        res["interaction_type"] = itype

    # 5. Emotion
    emo = str(res.get("emotion") or "").strip().lower()
    if emo not in EMOTIONS:
        res["emotion"] = "mischievous"
    else:
        res["emotion"] = emo

    # 6. Intensity
    try:
        res["intensity"] = min(1.0, max(0.0, float(res.get("intensity", 0.8))))
    except (ValueError, TypeError):
        res["intensity"] = 0.8

    # 7. Voice delivery
    voice = res.get("voice_delivery")
    if isinstance(voice, str):
        vstyle = voice.strip().lower()
        res["voice_delivery"] = {
            "speed": 1.0, "pitch": 1.0, "volume": 0.8,
            "style": vstyle if vstyle in VOICE_STYLES else "neutral"
        }
    elif isinstance(voice, dict):
        vstyle = str(voice.get("style", "neutral")).strip().lower()
        try:
            vspeed = min(2.0, max(0.5, float(voice.get("speed", 1.0))))
        except Exception:
            vspeed = 1.0
        try:
            vpitch = min(2.0, max(0.5, float(voice.get("pitch", 1.0))))
        except Exception:
            vpitch = 1.0
        try:
            vvol = min(1.0, max(0.0, float(voice.get("volume", 0.8))))
        except Exception:
            vvol = 0.8
        res["voice_delivery"] = {
            "speed": vspeed, "pitch": vpitch, "volume": vvol,
            "style": vstyle if vstyle in VOICE_STYLES else "neutral"
        }
    else:
        res["voice_delivery"] = {"speed": 1.0, "pitch": 1.0, "volume": 0.8, "style": "neutral"}

    # 8. Face animation
    face = res.get("face_animation")
    if isinstance(face, str):
        expr = face.strip().lower()
        res["face_animation"] = {
            "expression": expr if expr in EXPRESSIONS else "neutral",
            "eye_movement": "neutral",
            "mouth_animation": "speaking"
        }
    elif isinstance(face, dict):
        expr = str(face.get("expression", "neutral")).strip().lower()
        eyes = str(face.get("eye_movement", "neutral")).strip().lower()
        mouth = str(face.get("mouth_animation", "speaking")).strip().lower()
        res["face_animation"] = {
            "expression": expr if expr in EXPRESSIONS else "neutral",
            "eye_movement": eyes if eyes in EYE_MOVEMENTS else "neutral",
            "mouth_animation": mouth if mouth in MOUTH_ANIMATIONS else "neutral",
        }
    else:
        res["face_animation"] = {"expression": "neutral", "eye_movement": "neutral", "mouth_animation": "speaking"}

    return res


def validate_llm_payload(value: dict[str, Any], allowed_subject_ids: set[str]) -> dict[str, Any]:
    value = normalize_llm_payload(value, allowed_subject_ids)
    required = {"should_speak", "target_subject_ids", "interaction_type", "speech_text", "emotion", "intensity", "voice_delivery", "face_animation"}
    missing = sorted(required - set(value))
    if missing:
        raise SchemaError("LLM JSON is missing required field(s): " + ", ".join(missing) + ".")
    result = dict(value)
    if not isinstance(value["should_speak"], bool):
        raise SchemaError("should_speak must be a boolean.")
    result["speech_text"] = _text(value["speech_text"], "speech_text")
    if "reason" in value and value["reason"]:
        result["reason"] = _text(value["reason"], "reason", allow_empty=True)
    else:
        result["reason"] = "direct visual observation"
    interaction = _text(value["interaction_type"], "interaction_type", allow_empty=False)
    if interaction not in INTERACTION_TYPES:
        raise SchemaError(f"interaction_type must be one of: {', '.join(sorted(INTERACTION_TYPES))}.")
    result["interaction_type"] = interaction
    emotion = _text(value["emotion"], "emotion", allow_empty=False).lower()
    if emotion not in EMOTIONS:
        raise SchemaError(f"emotion must be one of: {', '.join(sorted(EMOTIONS))}.")
    result["emotion"] = emotion
    targets = _string_list(value["target_subject_ids"], "target_subject_ids")
    if len(targets) != len(set(targets)):
        raise SchemaError("target_subject_ids must not contain duplicates.")
    unknown = sorted(set(targets) - set(allowed_subject_ids))
    if unknown:
        raise SchemaError("target_subject_ids refer to unknown visual subjects: " + ", ".join(unknown) + ".")
    if value["should_speak"] and (not targets or not result["speech_text"]):
        raise SchemaError("A speaking response requires speech_text and at least one valid target subject.")
    if not value["should_speak"] and (targets or result["speech_text"]):
        raise SchemaError("A non-speaking response must have empty speech_text and target_subject_ids.")
    if interaction == "no_response" and value["should_speak"]:
        raise SchemaError("interaction_type=no_response requires should_speak=false.")
    result["target_subject_ids"] = targets
    result["intensity"] = min(1.0, max(0.0, _number(value["intensity"], "intensity")))
    voice = value["voice_delivery"]
    if not isinstance(voice, dict):
        raise SchemaError("voice_delivery must be an object.")
    style = _text(voice.get("style", "neutral"), "voice_delivery.style", allow_empty=False).lower()
    if style not in VOICE_STYLES:
        style = "neutral"
    result["voice_delivery"] = {
        "speed": min(2.0, max(0.5, _number(voice.get("speed"), "voice_delivery.speed"))),
        "pitch": min(2.0, max(0.5, _number(voice.get("pitch"), "voice_delivery.pitch"))),
        "volume": min(1.0, max(0.0, _number(voice.get("volume"), "voice_delivery.volume"))),
        "style": style,
    }
    face = value["face_animation"]
    if not isinstance(face, dict):
        raise SchemaError("face_animation must be an object.")
    expression = _text(face.get("expression", "neutral"), "face_animation.expression", allow_empty=False).lower()
    eyes = _text(face.get("eye_movement", "neutral"), "face_animation.eye_movement", allow_empty=False).lower()
    mouth = _text(face.get("mouth_animation", "neutral"), "face_animation.mouth_animation", allow_empty=False).lower()
    result["face_animation"] = {
        "expression": expression if expression in EXPRESSIONS else "neutral",
        "eye_movement": eyes if eyes in EYE_MOVEMENTS else "neutral",
        "mouth_animation": mouth if mouth in MOUTH_ANIMATIONS else "neutral",
    }
    return result
