from __future__ import annotations

import base64
import difflib
import io
import threading
from pathlib import Path
from typing import Any
from urllib.parse import urlparse, urlunparse

import httpx
import yaml
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
CUSTOM_PROMPTS_PATH = ROOT / "config" / "custom_prompts.yaml"
CUSTOM_PROMPT_MAX_CHARS = 5000
_CUSTOM_PROMPTS_LOCK = threading.Lock()


def load_yaml(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def load_config(path: str | Path | None = None) -> dict[str, Any]:
    if path:
        return load_yaml(Path(path))
    default_path = ROOT / "config" / "default.yaml"
    if default_path.exists():
        return load_yaml(default_path)
    return load_yaml(ROOT / "config.yaml")


def load_custom_prompts(path: Path | None = None) -> dict[str, str]:
    target = path or CUSTOM_PROMPTS_PATH
    if not target.exists():
        return {"vlm": "", "llm": ""}
    data = load_yaml(target)
    if not isinstance(data, dict):
        raise ValueError(f"Custom prompt file must contain a YAML mapping: {target}")
    result: dict[str, str] = {}
    for stage in ("vlm", "llm"):
        value = data.get(stage, "")
        if not isinstance(value, str):
            raise ValueError(f"Custom {stage.upper()} prompt must be text.")
        if len(value) > CUSTOM_PROMPT_MAX_CHARS:
            raise ValueError(f"Custom {stage.upper()} prompt exceeds {CUSTOM_PROMPT_MAX_CHARS} characters.")
        result[stage] = value
    return result


def load_prompt_defaults() -> dict[str, str]:
    vlm_path = ROOT / "prompts" / "vlm_system.txt"
    if not vlm_path.exists():
        vlm_path = ROOT / "prompts" / "vlm_header.txt"
    llm_path = ROOT / "prompts" / "llm_system.txt"
    if not llm_path.exists():
        llm_path = ROOT / "prompts" / "llm_header.txt"

    defaults = {
        "vlm": vlm_path.read_text(encoding="utf-8").strip(),
        "llm": llm_path.read_text(encoding="utf-8").strip(),
    }
    if not all(defaults.values()):
        raise ValueError("Default VLM and LLM header prompts must both be present and non-empty.")
    return defaults


def load_active_prompts(path: Path | None = None) -> dict[str, str]:
    """Resolve per-stage overrides, falling back to the checked-in defaults."""
    overrides = load_custom_prompts(path)
    defaults = load_prompt_defaults()
    return {stage: overrides[stage].strip() or defaults[stage] for stage in ("vlm", "llm")}


def save_custom_prompts(updates: dict[str, Any], path: Path | None = None) -> dict[str, str]:
    if not isinstance(updates, dict):
        raise ValueError("Custom prompts must be provided as a mapping.")
    unknown = set(updates) - {"vlm", "llm"}
    if unknown:
        raise ValueError(f"Unknown custom prompt field(s): {', '.join(sorted(unknown))}")
    target = path or CUSTOM_PROMPTS_PATH
    with _CUSTOM_PROMPTS_LOCK:
        result = load_custom_prompts(target)
        for stage, value in updates.items():
            if not isinstance(value, str):
                raise ValueError(f"Custom {stage.upper()} prompt must be text.")
            value = value.strip()
            if len(value) > CUSTOM_PROMPT_MAX_CHARS:
                raise ValueError(f"Custom {stage.upper()} prompt exceeds {CUSTOM_PROMPT_MAX_CHARS} characters.")
            result[stage] = value
        target.parent.mkdir(parents=True, exist_ok=True)
        temp = target.with_suffix(target.suffix + ".tmp")
        temp.write_text(yaml.safe_dump(result, allow_unicode=True, sort_keys=False), encoding="utf-8")
        temp.replace(target)
    return result


def reset_custom_prompts(stage: str | None = None, path: Path | None = None) -> dict[str, str]:
    if stage not in {None, "vlm", "llm"}:
        raise ValueError("Prompt reset stage must be 'vlm', 'llm', or 'all'.")
    updates = {stage: ""} if stage else {"vlm": "", "llm": ""}
    return save_custom_prompts(updates, path)


def local_base_url(value: str) -> str:
    parsed = urlparse(value)
    if parsed.scheme not in {"http", "https"} or parsed.hostname not in {"localhost", "127.0.0.1", "::1"}:
        raise ValueError(f"Only local loopback model servers are allowed, got: {value}")
    return value.rstrip("/")


def candidate_base_urls(server: dict[str, Any]) -> list[str]:
    """Return configured loopback endpoint first, then optional alternate local ports."""
    primary = local_base_url(str(server["base_url"]))
    urls = [primary]
    if not server.get("auto_port_switch", False):
        return urls
    parsed = urlparse(primary)
    hostname = parsed.hostname or "127.0.0.1"
    host_text = f"[{hostname}]" if ":" in hostname else hostname
    for raw_port in server.get("candidate_ports", []):
        port = int(raw_port)
        if not 1 <= port <= 65535:
            raise ValueError(f"Invalid local candidate port: {port}")
        netloc = f"{host_text}:{port}"
        candidate = urlunparse(parsed._replace(netloc=netloc)).rstrip("/")
        if candidate not in urls:
            urls.append(candidate)
    return urls


def get_server(config: dict[str, Any], name: str) -> dict[str, Any]:
    try:
        server = config["servers"][name]
    except KeyError as exc:
        raise ValueError(f"Unknown server {name!r}; configure it under servers in config.yaml") from exc
    result = {**server, "base_url": local_base_url(str(server["base_url"]))}
    result["candidate_base_urls"] = candidate_base_urls(result)
    return result


def image_data_uri(image: Image.Image) -> str:
    buffer = io.BytesIO()
    image.convert("RGB").save(buffer, format="JPEG", quality=88)
    encoded = base64.b64encode(buffer.getvalue()).decode("ascii")
    return f"data:image/jpeg;base64,{encoded}"


class LocalChatClient:
    """OpenAI-compatible chat client that scans only configured localhost ports."""

    def __init__(self, config: dict[str, Any], server_name: str, model: str | None = None):
        self.server_name = server_name
        self.server = get_server(config, server_name)
        self.candidates = self.server["candidate_base_urls"]
        self.base_url = self.candidates[0]
        self.timeout = float(self.server.get("timeout_seconds", 120))
        self.model = model
        self._models_by_url: dict[str, list[str] | None] = {}

    def _probe_models(self, base_url: str) -> list[str] | None:
        if self._models_by_url.get(base_url):
            return self._models_by_url[base_url]
        try:
            response = httpx.get(f"{base_url}/models", timeout=min(self.timeout, 15))
            response.raise_for_status()
            payload = response.json()
            models = [str(item.get("id", "")) for item in payload.get("data", []) if item.get("id")]
            if models:
                self._models_by_url[base_url] = models
            return models
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            return self._models_by_url.get(base_url)

    def _resolve(self, model: str | None = None) -> tuple[str, list[str]]:
        requested = model or self.model
        responding: list[tuple[str, list[str]]] = []
        for base in self.candidates:
            models = self._probe_models(base)
            if models is None:
                continue
            if requested and requested in models:
                self.base_url = base
                return base, models
            responding.append((base, models))
        if responding:
            # Preserve a useful model list for diagnostics, preferring the configured primary.
            base, models = responding[0]
            self.base_url = base
            return base, models
        tried = ", ".join(self.candidates)
        raise RuntimeError(f"No local {self.server_name} API responded on configured ports: {tried}")

    def list_models(self, model: str | None = None) -> list[str]:
        _, models = self._resolve(model)
        return models

    def chat(self, model: str, messages: list[dict[str, Any]], *, temperature: float,
             max_tokens: int, top_p: float | None = None, seed: int | None = None,
             repeat_penalty: float | None = None, keep_alive: str | None = None,
             response_format: dict[str, Any] | None = None) -> str:
        base_url, _ = self._resolve(model)
        body: dict[str, Any] = {"model": model, "messages": messages,
                                "temperature": temperature, "max_tokens": max_tokens}
        if top_p is not None:
            body["top_p"] = top_p
        if seed is not None:
            body["seed"] = seed
        if response_format is not None:
            body["response_format"] = response_format
        optional: dict[str, Any] = {}
        if repeat_penalty is not None:
            optional["repeat_penalty"] = repeat_penalty
        if keep_alive is not None:
            optional["keep_alive"] = keep_alive
        body.update(optional)
        url = f"{base_url}/chat/completions"
        try:
            response = httpx.post(url, json=body, timeout=self.timeout)
            if response.status_code in {400, 422}:
                # LM Studio or other OpenAI-compatible servers may reject Ollama-only fields or response_format.
                changed = False
                if "response_format" in body:
                    body.pop("response_format", None)
                    changed = True
                if optional:
                    for key in optional:
                        if key in body:
                            body.pop(key, None)
                            changed = True
                if changed:
                    response = httpx.post(url, json=body, timeout=self.timeout)
            response.raise_for_status()
            return str(response.json()["choices"][0]["message"].get("content", "")).strip()
        except httpx.HTTPError as exc:
            raise RuntimeError(f"Local model request failed at {url}: {exc}") from exc


def discover_models(config: dict[str, Any]) -> dict[str, list[str]]:
    found: dict[str, list[str]] = {}
    for name in config.get("servers", {}):
        client = LocalChatClient(config, name)
        try:
            models = client.list_models()
            found[client.base_url] = models
            if client.base_url != client.candidates[0]:
                print(f"[{name}] automatically switched API port: {client.candidates[0]} → {client.base_url}")
        except Exception as exc:
            print(f"[{name}] unavailable on configured local ports: {exc}")
            for base in client.candidates:
                found.setdefault(base, [])
    return found


def closest_models(requested: str, available: list[str]) -> list[str]:
    return difflib.get_close_matches(requested, available, n=5, cutoff=0.15)


def ensure_configured_models(config: dict[str, Any], *, need_vlm: bool = True, need_llm: bool = True) -> None:
    found = discover_models(config)
    for base, ids in found.items():
        print(f"[{base}] models: {', '.join(ids) if ids else '(none reported)'}")
    missing: list[str] = []
    for stage in ("vlm", "llm"):
        if stage == "vlm" and not need_vlm or stage == "llm" and not need_llm:
            continue
        spec = config["models"][stage]
        name = str(spec["name"])
        client = LocalChatClient(config, str(spec["server"]), model=name)
        try:
            models = client.list_models(model=name)
        except Exception as exc:
            missing.append(f"{stage}: no local API on {', '.join(client.candidates)} ({exc})")
            continue
        if name not in models:
            alternatives = [model_id for ids in found.values() for model_id in ids]
            suggestions = closest_models(name, alternatives)
            suffix = f" Closest matches: {', '.join(suggestions)}" if suggestions else " No close match was reported."
            missing.append(f"{stage}: configured model {name!r} is missing on {spec['server']} at {client.base_url}.{suffix}")
        elif client.base_url != client.candidates[0]:
            print(f"[{stage}] automatically switched API port to {client.base_url}")
    if missing:
        raise RuntimeError("Model preflight failed. Check config.yaml and load the exact model in your local server.\n" + "\n".join(missing))

    # Pre-warm both configured models concurrently so Ollama retains both in memory
    def _warm(stage_name: str) -> None:
        try:
            stage_spec = config["models"][stage_name]
            srv = get_server(config, str(stage_spec["server"]))
            base = srv["candidate_base_urls"][0]
            mname = str(stage_spec["name"])
            keep = str(stage_spec.get("keep_alive", "10m"))
            httpx.post(f"{base}/generate", json={"model": mname, "keep_alive": keep}, timeout=20)
        except Exception:
            pass

    threads = []
    if need_vlm and "vlm" in config.get("models", {}):
        threads.append(threading.Thread(target=_warm, args=("vlm",), daemon=True))
    if need_llm and "llm" in config.get("models", {}):
        threads.append(threading.Thread(target=_warm, args=("llm",), daemon=True))
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=10)
