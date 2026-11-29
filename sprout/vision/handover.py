from __future__ import annotations

import json
from copy import deepcopy
from datetime import datetime, timezone
from typing import Any


def build_handover(*, request_id: str, observations: dict[str, Any], trigger: str,
                   detection: dict[str, Any] | None, light: dict[str, Any] | None,
                   recent_lines: list[str], current_emotion: str = "neutral",
                   detected_at: str | None = None) -> dict[str, Any]:
    """Build a typed, JSON-serializable LLM handover from actual pipeline state."""
    context: dict[str, Any] = {
        "trigger": trigger,
        "interaction_type": "new_subject_detected" if trigger != "sun" else "bright_light_candidate_detected",
        "detected_at": detected_at or datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    if detection is not None:
        context["detection"] = deepcopy(detection)
    if light is not None:
        context["light_observation"] = deepcopy(light)
    return {
        "request_id": request_id,
        "source": "vlm",
        "visual_observations": deepcopy(observations),
        "interaction_context": context,
        "sprout_state": {
            "current_emotion": current_emotion,
            "is_speaking": False,
            "available_candy": False,
        },
        "recent_conversation": list(recent_lines[-5:]),
        "available_actions": {
            "can_speak": False,
            "can_offer_candy": False,
            "tts_connected": False,
            "face_animation_connected": False,
            "physical_action_connected": False,
        },
    }


def handover_json(payload: dict[str, Any]) -> str:
    return json.dumps(payload, ensure_ascii=False, indent=2)
