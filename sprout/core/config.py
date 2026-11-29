"""Configuration loader and schema manager for SPROUT."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import yaml

from sprout.core.paths import BEHAVIOR_CONFIG_PATH, DEFAULT_CONFIG_PATH, REPO_ROOT


def load_yaml_file(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    with path.open("r", encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def deep_merge(base: dict[str, Any], update: dict[str, Any]) -> dict[str, Any]:
    for k, v in update.items():
        if isinstance(v, dict) and k in base and isinstance(base[k], dict):
            base[k] = deep_merge(base[k], v)
        else:
            base[k] = v
    return base


class SproutConfig:
    def __init__(self, config_dict: dict[str, Any] | None = None):
        self._raw = config_dict or {}

    @classmethod
    def load(cls, custom_path: Path | str | None = None) -> SproutConfig:
        config: dict[str, Any] = {}
        # 1. Base default.yaml
        if DEFAULT_CONFIG_PATH.exists():
            config = deep_merge(config, load_yaml_file(DEFAULT_CONFIG_PATH))

        # 2. Behavior config
        if BEHAVIOR_CONFIG_PATH.exists():
            behavior_data = load_yaml_file(BEHAVIOR_CONFIG_PATH)
            config["behavior"] = behavior_data

        # 3. Optional local.yaml override
        local_path = REPO_ROOT / "config" / "local.yaml"
        if local_path.exists():
            config = deep_merge(config, load_yaml_file(local_path))

        # 4. Custom path override
        if custom_path:
            p = Path(custom_path)
            if p.exists():
                config = deep_merge(config, load_yaml_file(p))

        # 5. Environment overrides
        if "SPROUT_HOST" in os.environ:
            config.setdefault("server", {})["host"] = os.environ["SPROUT_HOST"]
        if "SPROUT_PORT" in os.environ:
            config.setdefault("server", {})["port"] = int(os.environ["SPROUT_PORT"])
        if "ROVER_IP" in os.environ:
            config.setdefault("rover", {})["ip"] = os.environ["ROVER_IP"]

        return cls(config)

    def get(self, key: str, default: Any = None) -> Any:
        return self._raw.get(key, default)

    def __getitem__(self, key: str) -> Any:
        return self._raw[key]

    @property
    def raw(self) -> dict[str, Any]:
        return self._raw
