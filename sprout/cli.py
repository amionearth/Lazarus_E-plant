"""SPROUT CLI interface."""

from __future__ import annotations

import argparse
import json
import logging
import os
import platform
import subprocess
import sys
import urllib.request
from pathlib import Path

logger = logging.getLogger("sprout.cli")


def cmd_run(args: argparse.Namespace) -> int:
    """Launch unified SPROUT server and robot runtime."""
    print("Starting SPROUT Unified Rover Server...")
    from sprout.server.app import run_server
    return run_server(sim_mode=False, host=args.host, port=args.port)


def cmd_sim(args: argparse.Namespace) -> int:
    """Launch SPROUT in simulation mode (no hardware required)."""
    print("Starting SPROUT Simulation Mode...")
    from sprout.server.app import run_server
    return run_server(sim_mode=True, host=args.host, port=args.port)


def cmd_models(args: argparse.Namespace) -> int:
    """Inspect local Ollama models and compare with SPROUT requirements."""
    print("=" * 60)
    print("SPROUT MODEL AUDIT")
    print("=" * 60)
    
    ollama_endpoint = os.getenv("OLLAMA_HOST", "http://127.0.0.1:11434")
    if not ollama_endpoint.startswith("http://") and not ollama_endpoint.startswith("https://"):
        ollama_endpoint = f"http://{ollama_endpoint}"
    ollama_endpoint = ollama_endpoint.replace("0.0.0.0", "127.0.0.1")
    print(f"Ollama Endpoint: {ollama_endpoint}")
    
    installed_models: list[str] = []
    try:
        req = urllib.request.Request(f"{ollama_endpoint}/api/tags")
        with urllib.request.urlopen(req, timeout=3.0) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            installed_models = [m["name"] for m in data.get("models", [])]
            print(f"\n[OK] Ollama is reachable. Found {len(installed_models)} installed model(s):")
            for m in installed_models:
                print(f"  - {m}")
    except Exception as exc:
        print(f"\n[FAIL] Could not query Ollama at {ollama_endpoint}: {exc}")
        print("  Ensure Ollama is running: 'ollama serve'")

    configured_models = {
        "VLM (Vision)": "hf.co/ggml-org/SmolVLM-256M-Instruct-GGUF:Q8_0",
        "LLM (Personality)": "LiquidAI/lfm2.5-1.2b-instruct:latest"
    }

    print("\nRequired Ollama Models Status:")
    for role, name in configured_models.items():
        present = any(name in m or m.startswith(name.split(":")[0]) for m in installed_models)
        status = "[INSTALLED]" if present else "[MISSING]"
        print(f"  {role:20s}: {name:48s} {status}")
        if not present:
            print(f"    --> Install command: ollama run {name}")

    # Check local ONNX models
    models_dir = Path(__file__).resolve().parent.parent / "models"
    kiwi_onnx = models_dir / "kiwi.onnx"
    print(f"\nWake Word Model:")
    print(f"  models/kiwi.onnx: {'[FOUND]' if kiwi_onnx.exists() else '[MISSING]'}")

    return 0


def cmd_doctor(args: argparse.Namespace) -> int:
    """Comprehensive environment, model, hardware and dependency check."""
    print("=" * 60)
    print("SPROUT SYSTEM DOCTOR")
    print("=" * 60)
    
    all_ok = True

    # 1. Python version
    py_ver = platform.python_version()
    print(f"1. Python Version: {py_ver} ... ", end="")
    if sys.version_info >= (3, 11):
        print("[PASS]")
    else:
        print("[FAIL] (Requires Python 3.11+)")
        all_ok = False

    # 2. Cactus Mirage
    print("2. Cactus Mirage Perception SDK ... ", end="")
    try:
        import cactus
        print(f"[PASS] (v{getattr(cactus, '__version__', 'unknown')})")
    except ImportError:
        print("[FAIL] ('cactus-compute' not installed)")
        all_ok = False

    # 3. OpenCV
    print("3. OpenCV (cv2) ... ", end="")
    try:
        import cv2
        print(f"[PASS] (v{cv2.__version__})")
    except ImportError:
        print("[FAIL] ('opencv-python' not installed)")
        all_ok = False

    # 4. OpenWakeWord & Silero VAD
    print("4. Acoustic Models (openWakeWord & Silero VAD) ... ", end="")
    try:
        import openwakeword
        import silero_vad
        print("[PASS]")
    except ImportError as exc:
        print(f"[FAIL] ({exc})")
        all_ok = False

    # 5. Piper TTS
    print("5. Neural TTS (Piper) ... ", end="")
    try:
        import piper
        print("[PASS]")
    except ImportError:
        print("[FAIL] ('piper-tts' not installed)")
        all_ok = False

    # 6. Wake ONNX file
    models_dir = Path(__file__).resolve().parent.parent / "models"
    kiwi_onnx = models_dir / "kiwi.onnx"
    print(f"6. Wake-word Model ({kiwi_onnx.name}) ... ", end="")
    if kiwi_onnx.exists():
        print(f"[PASS] ({kiwi_onnx.stat().st_size} bytes)")
    else:
        print("[FAIL] (Missing models/kiwi.onnx)")
        all_ok = False

    # 7. Ollama Reachability
    ollama_endpoint = os.getenv("OLLAMA_HOST", "http://127.0.0.1:11434")
    if not ollama_endpoint.startswith("http://") and not ollama_endpoint.startswith("https://"):
        ollama_endpoint = f"http://{ollama_endpoint}"
    ollama_endpoint = ollama_endpoint.replace("0.0.0.0", "127.0.0.1")
    print(f"7. Ollama Local Daemon ({ollama_endpoint}) ... ", end="")
    try:
        req = urllib.request.Request(f"{ollama_endpoint}/api/tags")
        with urllib.request.urlopen(req, timeout=2.0) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            models = [m["name"] for m in data.get("models", [])]
            print(f"[PASS] ({len(models)} models available)")
    except Exception:
        print("[WARN] (Ollama unreachable. Simulation will use mock models)")

    # 8. Certificate Check
    certs_dir = Path(__file__).resolve().parent.parent / "certs"
    cert_file = certs_dir / "sprout_server.crt"
    key_file = certs_dir / "sprout_server.key"
    print("8. HTTPS TLS Certificates ... ", end="")
    if cert_file.exists() and key_file.exists():
        print("[PASS] (Found)")
    else:
        print("[NOTICE] (Certificates will be generated on startup)")

    print("=" * 60)
    print("Doctor Status:", "ALL CHECKS PASSED" if all_ok else "SOME CHECKS REQUIRE ATTENTION")
    print("=" * 60)
    return 0 if all_ok else 1


def cmd_test(args: argparse.Namespace) -> int:
    """Run SPROUT test suite via pytest."""
    repo_root = Path(__file__).resolve().parent.parent
    cmd = [sys.executable, "-m", "pytest", str(repo_root / "tests"), "-v"]
    if args.filter:
        cmd.extend(["-k", args.filter])
    print(f"Executing: {' '.join(cmd)}")
    return subprocess.run(cmd, cwd=str(repo_root)).returncode


def cmd_bench(args: argparse.Namespace) -> int:
    """Run pipeline latency and performance benchmarks."""
    print("Running SPROUT pipeline benchmarks...")
    from sprout.vision.benchmark import run_benchmarks
    return run_benchmarks()


def main() -> int:
    parser = argparse.ArgumentParser(
        prog="python -m sprout",
        description="SPROUT: Autonomous Plant-Pet Rover Unified Robotics Platform"
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    # run
    p_run = subparsers.add_parser("run", help="Run unified rover server")
    p_run.add_argument("--host", default="0.0.0.0", help="Host bind address")
    p_run.add_argument("--port", type=int, default=8443, help="Port (default: 8443)")
    p_run.set_defaults(func=cmd_run)

    # sim
    p_sim = subparsers.add_parser("sim", help="Run in simulation mode (no hardware required)")
    p_sim.add_argument("--host", default="0.0.0.0", help="Host bind address")
    p_sim.add_argument("--port", type=int, default=8443, help="Port (default: 8443)")
    p_sim.set_defaults(func=cmd_sim)

    # doctor
    p_doc = subparsers.add_parser("doctor", help="Verify dependencies, models and environment")
    p_doc.set_defaults(func=cmd_doctor)

    # models
    p_mod = subparsers.add_parser("models", help="Inspect local Ollama and ONNX models")
    p_mod.set_defaults(func=cmd_models)

    # test
    p_tst = subparsers.add_parser("test", help="Run automated test suite")
    p_tst.add_argument("-k", "--filter", default="", help="Filter tests by expression")
    p_tst.set_defaults(func=cmd_test)

    # bench
    p_bnc = subparsers.add_parser("bench", help="Run latency and throughput benchmarks")
    p_bnc.set_defaults(func=cmd_bench)

    args = parser.parse_args()
    return args.func(args)
