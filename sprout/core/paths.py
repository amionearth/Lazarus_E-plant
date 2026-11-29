"""Central project paths definition for SPROUT."""

from __future__ import annotations

import os
from pathlib import Path

# SPROUT_MASTER repository root directory
REPO_ROOT = Path(__file__).resolve().parents[2]

# Standard directories
CONFIG_DIR = REPO_ROOT / "config"
PROMPTS_DIR = REPO_ROOT / "prompts"
MODELS_DIR = REPO_ROOT / "models"
WEB_DIR = REPO_ROOT / "web"
FIRMWARE_DIR = REPO_ROOT / "firmware"
DOCS_DIR = REPO_ROOT / "docs"
CERTS_DIR = REPO_ROOT / "certs"

# Key configuration files
DEFAULT_CONFIG_PATH = CONFIG_DIR / "default.yaml"
BEHAVIOR_CONFIG_PATH = CONFIG_DIR / "behavior.yaml"
BANKS_CONFIG_PATH = CONFIG_DIR / "banks.yaml"
EMOTION_MAP_PATH = CONFIG_DIR / "emotion_map.yaml"
CUSTOM_PROMPTS_PATH = CONFIG_DIR / "custom_prompts.yaml"

# Ephemeral output directories
OUTPUTS_DIR = REPO_ROOT / "outputs"
RECORDINGS_DIR = REPO_ROOT / "recordings"
LOGS_DIR = REPO_ROOT / "logs"

def ensure_dirs() -> None:
    """Ensure all required ephemeral directories exist."""
    for d in (CONFIG_DIR, PROMPTS_DIR, MODELS_DIR, CERTS_DIR, OUTPUTS_DIR, RECORDINGS_DIR, LOGS_DIR):
        d.mkdir(parents=True, exist_ok=True)
