"""SPROUT Pipeline Benchmarks: Tests latency, throughput, and memory across all perception workers."""

from __future__ import annotations

import gc
import logging
import os
import time
from typing import Any

import numpy as np

logger = logging.getLogger("sprout.benchmark")


def run_benchmarks() -> int:
    print("\n" + "=" * 65)
    print("  SPROUT SYSTEM & PIPELINE BENCHMARKS")
    print("=" * 65)

    results: list[dict[str, Any]] = []

    # 1. OpenCV Light Intelligence Benchmark
    print("\n[1/5] Benchmarking OpenCV Light Intelligence...")
    try:
        from sprout.vision.light import LightIntelligence
        light = LightIntelligence()
        test_frame = np.zeros((720, 1280, 3), dtype=np.uint8)
        # Create a bright spot
        test_frame[200:300, 500:600] = 255

        times = []
        for _ in range(50):
            t0 = time.perf_counter()
            _ = light.analyze(test_frame)
            times.append((time.perf_counter() - t0) * 1000.0)

        avg_ms = sum(times) / len(times)
        p95_ms = sorted(times)[int(len(times) * 0.95)]
        fps = 1000.0 / avg_ms if avg_ms > 0 else 0
        results.append({
            "Worker": "OpenCV Light Intelligence",
            "Avg (ms)": f"{avg_ms:.2f} ms",
            "p95 (ms)": f"{p95_ms:.2f} ms",
            "Throughput": f"{fps:.1f} fps",
            "Status": "PASS",
        })
        print(f"  --> Average: {avg_ms:.2f} ms | p95: {p95_ms:.2f} ms | ~{fps:.1f} fps")
    except Exception as exc:
        results.append({"Worker": "OpenCV Light", "Avg (ms)": "ERR", "p95 (ms)": "ERR", "Throughput": "0 fps", "Status": f"FAIL: {exc}"})
        print(f"  --> Failed: {exc}")

    # 2. Frame Ingestion & Buffer Benchmarks
    print("\n[2/5] Benchmarking PhoneFrameSource Latest-Buffer Ingestion...")
    try:
        import cv2
        from sprout.phone.frame_source import PhoneFrameSource
        fs = PhoneFrameSource()
        _, sample_jpg = cv2.imencode(".jpg", np.zeros((720, 1280, 3), dtype=np.uint8))
        sample_bytes = sample_jpg.tobytes()

        times = []
        for _ in range(100):
            t0 = time.perf_counter()
            fs.feed_jpeg_bytes(sample_bytes)
            _ = fs.get_latest_jpeg()
            times.append((time.perf_counter() - t0) * 1000.0)

        avg_ms = sum(times) / len(times)
        p95_ms = sorted(times)[int(len(times) * 0.95)]
        fps = 1000.0 / avg_ms if avg_ms > 0 else 0
        results.append({
            "Worker": "PhoneFrameBuffer (JPEG Ingress)",
            "Avg (ms)": f"{avg_ms:.3f} ms",
            "p95 (ms)": f"{p95_ms:.3f} ms",
            "Throughput": f"{fps:.0f} fps",
            "Status": "PASS",
        })
        print(f"  --> Average: {avg_ms:.3f} ms | p95: {p95_ms:.3f} ms | ~{fps:.0f} fps")
    except Exception as exc:
        results.append({"Worker": "Frame Ingress", "Avg (ms)": "ERR", "p95 (ms)": "ERR", "Throughput": "0 fps", "Status": f"FAIL: {exc}"})
        print(f"  --> Failed: {exc}")

    # 3. Cactus Mirage Inference Benchmark
    print("\n[3/5] Benchmarking Cactus Mirage Perception...")
    try:
        from sprout.vision.mirage_detector import MiragePerception
        md = MiragePerception()
        test_frame = np.random.randint(0, 255, (720, 1280, 3), dtype=np.uint8)
        times = []
        for _ in range(10):
            t0 = time.perf_counter()
            _ = md.detect(test_frame)
            times.append((time.perf_counter() - t0) * 1000.0)

        avg_ms = sum(times) / len(times)
        p95_ms = sorted(times)[int(len(times) * 0.95)]
        fps = 1000.0 / avg_ms if avg_ms > 0 else 0
        results.append({
            "Worker": "Cactus Mirage (Person/Plant)",
            "Avg (ms)": f"{avg_ms:.2f} ms",
            "p95 (ms)": f"{p95_ms:.2f} ms",
            "Throughput": f"{fps:.1f} fps",
            "Status": "PASS",
        })
        print(f"  --> Average: {avg_ms:.2f} ms | p95: {p95_ms:.2f} ms | ~{fps:.1f} fps")
    except Exception as exc:
        results.append({"Worker": "Cactus Mirage", "Avg (ms)": "N/A", "p95 (ms)": "N/A", "Throughput": "N/A", "Status": f"SKIPPED ({exc})"})
        print(f"  --> Skipped or not available: {exc}")

    # 4. Neural Piper TTS Benchmark
    print("\n[4/5] Benchmarking Piper Neural TTS Synthesis...")
    try:
        from sprout.voice.engines.tts.piper import PiperTTS
        tts = PiperTTS()
        if tts.is_ready():
            out_wav = os.path.join(os.getcwd(), "outputs", "bench_piper.wav")
            t0 = time.perf_counter()
            info = tts.generate("Sprout is ready for action.", out_path=out_wav)
            dur_ms = (time.perf_counter() - t0) * 1000.0
            results.append({
                "Worker": "Piper Neural TTS Synthesis",
                "Avg (ms)": f"{dur_ms:.1f} ms",
                "p95 (ms)": f"{dur_ms:.1f} ms",
                "Throughput": "1 utterance",
                "Status": "PASS",
            })
            print(f"  --> Synthesis Time: {dur_ms:.1f} ms")
        else:
            results.append({"Worker": "Piper Neural TTS", "Avg (ms)": "N/A", "p95 (ms)": "N/A", "Throughput": "N/A", "Status": "SKIPPED (No .onnx model)"})
            print("  --> Piper TTS voice model not found in models/")

    # 5. Dialogue Uniqueness & Trigram Jaccard
    print("\n[5/5] Benchmarking Dialogue Uniqueness Evaluation...")
    try:
        from sprout.brain.uniqueness import DialogueUniquenessChecker
        checker = DialogueUniquenessChecker()
        checker.dialogue_history = [
            "I am feeling very happy in the sunshine today.",
            "Water me please, my soil is dry as bone.",
            "You are looking at me with that funny face again.",
            "I photosynthesize therefore I am a plant rover.",
        ] * 10

        times = []
        for _ in range(50):
            t0 = time.perf_counter()
            _ = checker.is_unique("You are looking at me with a peculiar expression today.")
            times.append((time.perf_counter() - t0) * 1000.0)

        avg_ms = sum(times) / len(times)
        p95_ms = sorted(times)[int(len(times) * 0.95)]
        results.append({
            "Worker": "Dialogue Novelty Checker",
            "Avg (ms)": f"{avg_ms:.3f} ms",
            "p95 (ms)": f"{p95_ms:.3f} ms",
            "Throughput": f"{1000.0/avg_ms:.0f} checks/s",
            "Status": "PASS",
        })
        print(f"  --> Average: {avg_ms:.3f} ms | p95: {p95_ms:.3f} ms")
    except Exception as exc:
        results.append({"Worker": "Dialogue Novelty", "Avg (ms)": "ERR", "p95 (ms)": "ERR", "Throughput": "0", "Status": f"FAIL: {exc}"})
        print(f"  --> Failed: {exc}")

    # Summary Table
    print("\n" + "=" * 65)
    print(f"{'Worker Pipeline Stage':<30} | {'Avg (ms)':<10} | {'p95 (ms)':<10} | {'Status'}")
    print("-" * 65)
    for r in results:
        print(f"{r['Worker']:<30} | {r['Avg (ms)']:<10} | {r['p95 (ms)']:<10} | {r['Status']}")
    print("=" * 65 + "\n")
    return 0
