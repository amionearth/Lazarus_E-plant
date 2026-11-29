from __future__ import annotations

import argparse
import json
import os
import sys
import time
import traceback
from pathlib import Path
from typing import Any

import cv2
import psutil

from .common import ROOT, ensure_configured_models, load_config
from .detector import Detector, IntervalGate, TriggerTracker
from .llm import LineWriter
from .metrics import aggregate
from .pipeline import Pipeline
from .report import new_run_dir, write_report

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}


def log_runtime_error(message: str, exc: BaseException) -> None:
    log_path = ROOT / "sprout_crash.log"
    with log_path.open("a", encoding="utf-8") as log:
        log.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {message}\n")
        log.write("".join(traceback.format_exception(exc)) + "\n")


def make_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--config", default=argparse.SUPPRESS, help="Path to config.yaml")
    common.add_argument("--mock-vlm", action="store_true", default=argparse.SUPPRESS, help="Use a canned VLM response")
    common.add_argument("--mock-llm", action="store_true", default=argparse.SUPPRESS, help="Use canned LLM lines")
    common.add_argument("--vlm-model", default=argparse.SUPPRESS, help="Override configured VLM model id")
    common.add_argument("--llm-model", default=argparse.SUPPRESS, help="Override configured LLM model id")
    common.add_argument("--seed", type=int, default=argparse.SUPPRESS, help="Seed mode/angle selection; each LLM call still gets a fresh seed")
    parser = argparse.ArgumentParser(prog="python -m sprout_test.cli", description="Local Sprout ML → VLM → LLM test harness", parents=[common])
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("discover", parents=[common], help="List local models and check YOLO weights")
    single = sub.add_parser("single", parents=[common], help="Run the full chain on one image")
    single.add_argument("image")
    single.add_argument("--repeats", type=int, default=None)
    run = sub.add_parser("run", parents=[common], help="Run a labelled image-folder batch and save reports")
    run.add_argument("--images", default=str(ROOT / "test_images"))
    run.add_argument("--repeats", type=int, default=None)
    run.add_argument("--output-dir", default=None)
    live = sub.add_parser("live", parents=[common], help="Run the live webcam trigger harness")
    live.add_argument("--camera", type=int, default=0)
    dashboard = sub.add_parser("dashboard", parents=[common], help="Open the local live perception dashboard")
    dashboard.add_argument("--camera", type=int, default=0)
    dashboard.add_argument("--host", default=None, help="Loopback host only")
    dashboard.add_argument("--port", type=int, default=None, help="Dashboard port; tries configured nearby ports if busy")
    dashboard.add_argument("--no-browser", action="store_true", help="Do not open a browser automatically")
    bench = sub.add_parser("bench", parents=[common], help="Benchmark each stage on a sample image")
    bench.add_argument("--repeats", type=int, default=10)
    bench.add_argument("--image", default=None)
    bench.add_argument("--output-dir", default=None)
    return parser


def prepare_config(args: argparse.Namespace) -> dict[str, Any]:
    config = load_config(args.config)
    if args.vlm_model:
        config["models"]["vlm"]["name"] = args.vlm_model
    if args.llm_model:
        config["models"]["llm"]["name"] = args.llm_model
    return config


def preflight(config: dict[str, Any], args: argparse.Namespace) -> None:
    ensure_configured_models(config, need_vlm=not args.mock_vlm, need_llm=not args.mock_llm)


def folder_label(path: Path) -> str:
    name = path.parent.name.lower()
    return name if name in {"plant", "human", "sun", "negative"} else "unknown"


def images_under(path: Path) -> list[Path]:
    return sorted(p for p in path.rglob("*") if p.is_file() and p.suffix.lower() in IMAGE_EXTS)


def run_cli(args: argparse.Namespace) -> int:
    for key, value in {"config": None, "mock_vlm": False, "mock_llm": False,
                       "vlm_model": None, "llm_model": None, "seed": None}.items():
        if not hasattr(args, key):
            setattr(args, key, value)
    config = prepare_config(args)
    if args.command == "discover":
        model_error = None
        try:
            ensure_configured_models(config)
        except Exception as exc:
            model_error = exc
        detector = Detector(config)
        print(f"YOLO weights loaded: {detector.weights_used}")
        print("Detector device: CPU")
        if model_error:
            raise model_error
        return 0

    if args.command == "single":
        preflight(config, args)
        image = Path(args.image).expanduser().resolve()
        if not image.is_file():
            raise FileNotFoundError(f"Image not found: {image}")
        pipeline = Pipeline(config, mock_vlm=args.mock_vlm, mock_llm=args.mock_llm, seed=args.seed)
        repeats = args.repeats or int(config.get("runs", {}).get("default_repeats", 5))
        records = pipeline.process_image(image, folder_label(image), repeats)
        for record in records:
            print(json.dumps(record, indent=2, ensure_ascii=False))
        return 0

    if args.command == "run":
        preflight(config, args)
        image_root = Path(args.images).expanduser().resolve()
        if not image_root.is_dir():
            raise NotADirectoryError(f"Image folder not found: {image_root}")
        image_files = images_under(image_root)
        if not image_files:
            raise RuntimeError(f"No supported images found under {image_root}. Add JPG/PNG files to plant/, human/, sun/ or negative/.")
        repeats = args.repeats or int(config.get("runs", {}).get("default_repeats", 5))
        pipeline = Pipeline(config, mock_vlm=args.mock_vlm, mock_llm=args.mock_llm, seed=args.seed)
        process = psutil.Process(os.getpid())
        peak_rss = process.memory_info().rss / 1024**2
        records: list[dict[str, Any]] = []
        for i, image in enumerate(image_files, start=1):
            print(f"[{i}/{len(image_files)}] {image}", flush=True)
            records.extend(pipeline.process_image(image, folder_label(image), repeats))
            peak_rss = max(peak_rss, process.memory_info().rss / 1024**2)
        summary = aggregate(records, config, peak_rss)
        outdir = Path(args.output_dir).expanduser().resolve() if args.output_dir else new_run_dir(ROOT / "results")
        write_report(records, summary, outdir)
        print(f"\nRun {'PASSED' if summary['passed'] else 'FAILED'}: {outdir}")
        print(f"Summary: {outdir / 'summary.md'}")
        print(json.dumps(summary, indent=2))
        return 0 if summary["passed"] else 2

    if args.command == "live":
        preflight(config, args)
        pipeline = Pipeline(config, mock_vlm=args.mock_vlm, mock_llm=args.mock_llm, seed=args.seed)
        settings = config.get("detector", {})
        tracker = TriggerTracker(int(settings.get("stable_frames", 5)), float(settings.get("cooldown_seconds", 30)),
            stable_frames_by_label={"plant": int(settings.get("plant_stable_frames", 3)),
                                    "sun": int(settings.get("light_stable_frames", 1))})
        recovery_after = max(1, int(settings.get("recovery_after_errors", 3)))
        light_scan_gate = IntervalGate(float(settings.get("light_scan_interval_seconds", 20)))
        light_scan = {"detected": False, "blob": None, "mean_brightness": None, "is_dark": None}
        detector_errors = 0
        recovery_attempts = 0
        cap = cv2.VideoCapture(args.camera)
        if not cap.isOpened():
            raise RuntimeError(f"Cannot open camera index {args.camera}. Check webcam permissions and --camera index.")
        priority = {"human": 0, "plant": 1, "sun": 2}
        print("Live mode: press q in the video window to quit.")
        try:
            while True:
                ok, frame = cap.read()
                if not ok:
                    print("Camera frame unavailable; retrying.", flush=True)
                    time.sleep(0.2)
                    continue
                started = time.perf_counter()
                try:
                    light_scanned = False
                    if light_scan_gate.due(time.monotonic()):
                        light_scan = pipeline.detector.bright_blob(frame)
                        light_scanned = True
                    output = pipeline.detect(frame, include_light=False)
                    output["sun"] = light_scan
                    detector_errors = 0
                except Exception as exc:
                    detector_errors += 1
                    log_runtime_error(f"Live detector frame failed ({detector_errors} consecutive): {exc}", exc)
                    cv2.putText(frame, f"Detector recovering ({detector_errors}): {str(exc)[:70]}",
                                (10, 28), cv2.FONT_HERSHEY_SIMPLEX, .55, (30, 30, 230), 2)
                    cv2.imshow("Sprout live harness", frame)
                    if cv2.waitKey(1) & 0xFF == ord("q"):
                        break
                    if detector_errors >= recovery_after:
                        backoff = min(8.0, float(2 ** min(recovery_attempts, 3)))
                        print(f"Repeated detector error; reloading CPU detector after {backoff:.0f}s.", flush=True)
                        time.sleep(backoff)
                        recovery_attempts += 1
                        detector_errors = 0
                        try:
                            pipeline.detector = Detector(config)
                            print("CPU detector reloaded; resuming webcam processing.", flush=True)
                        except Exception as reload_exc:
                            log_runtime_error(f"Live detector recovery failed: {reload_exc}", reload_exc)
                    continue
                found: dict[str, dict[str, Any]] = {}
                for det in output["detections"]:
                    trigger = "human" if det["class_id"] == 0 else "plant" if det["class_id"] == 58 else None
                    if trigger and (trigger not in found or det["confidence"] > found[trigger]["confidence"]):
                        found[trigger] = det
                    x1, y1, x2, y2 = map(int, det["xyxy"])
                    cv2.rectangle(frame, (x1, y1), (x2, y2), (30, 180, 80), 2)
                    cv2.putText(frame, f"{det['label']} {det['confidence']:.2f}", (x1, max(20, y1 - 6)), cv2.FONT_HERSHEY_SIMPLEX, .5, (30, 180, 80), 1)
                light_blob = output["sun"].get("blob")
                if output["sun"].get("detected") and light_blob:
                    x = int(light_blob["x"])
                    cv2.line(frame, (x, 0), (x, frame.shape[0]), (40, 190, 250), 2)
                    cv2.putText(frame, f"LIGHT {light_blob['direction']} {light_blob['peak_brightness']}/255", (max(8, x - 120), 24),
                                cv2.FONT_HERSHEY_SIMPLEX, .55, (40, 190, 250), 2)
                present = set(found)
                if light_scanned and output["sun"]["detected"]:
                    present.add("sun")
                fired = tracker.update(present)
                for trigger in fired[:1]:
                    det = found.get(trigger)
                    try:
                        record = pipeline.process_event(image_path=Path(f"camera_{args.camera}"), frame=output["frame"], trigger=trigger,
                            box=det["xyxy"] if det else None, detection=det, sun=output["sun"] if trigger == "sun" else None,
                            ground_truth="live", detection_seconds=time.perf_counter() - started)
                        line = record.get("llm", {}).get("line", "")
                    except Exception as exc:
                        line = f"{trigger} detected; local model request failed."
                        log_runtime_error(f"Live {trigger} VLM/LLM event failed: {exc}", exc)
                        print(f"[error] {exc}", flush=True)
                    finally:
                        tracker.acknowledge(trigger)
                    print(f"[{'light' if trigger == 'sun' else trigger}] {line}", flush=True)
                    cv2.putText(frame, line[:100], (10, frame.shape[0] - 18), cv2.FONT_HERSHEY_SIMPLEX, .55, (20, 30, 220), 2)
                cv2.imshow("Sprout live harness", frame)
                if cv2.waitKey(1) & 0xFF == ord("q"):
                    break
        finally:
            cap.release()
            cv2.destroyAllWindows()
        return 0

    if args.command == "dashboard":
        from .webapp import run_dashboard
        run_dashboard(config, camera_index=args.camera, host=args.host, port=args.port,
                      open_browser=not args.no_browser)
        return 0

    if args.command == "bench":
        preflight(config, args)
        image = Path(args.image).expanduser().resolve() if args.image else None
        if image is None:
            files = images_under(ROOT / "test_images")
            if not files:
                raise RuntimeError("bench needs a sample image: pass --image PATH or add an image under test_images/")
            image = files[0]
        if not image.is_file():
            raise FileNotFoundError(f"Sample image not found: {image}")
        pipeline = Pipeline(config, mock_vlm=args.mock_vlm, mock_llm=args.mock_llm, seed=args.seed)
        process = psutil.Process(os.getpid())
        results: dict[str, Any] = {"image": str(image), "repeats": args.repeats, "stages": {}}
        before = process.memory_info().rss / 1024**2
        detections: list[float] = []
        output = None
        for _ in range(max(1, args.repeats)):
            t0 = time.perf_counter(); output = pipeline.detect(image); detections.append(time.perf_counter() - t0)
        assert output is not None
        detector_rss = process.memory_info().rss / 1024**2
        results["stages"]["detector"] = {"mean_seconds": sum(detections) / len(detections), "samples_seconds": detections,
                                             "rss_delta_mb": detector_rss - before, "rss_mb": detector_rss}
        detection = next((d for d in output["detections"] if d["class_id"] == 0), None)
        if detection is not None:
            trigger = "human"
        else:
            detection = next((d for d in output["detections"] if d["class_id"] == 58), None)
            trigger = "plant" if detection is not None else "sun" if output["sun"].get("detected") else "plant"
        event_samples: list[dict[str, Any]] = []
        vlm_times: list[float] = []
        handover_times: list[float] = []
        llm_times: list[float] = []
        vlm_statuses: list[str] = []
        llm_statuses: list[str] = []
        event_rss_before = process.memory_info().rss / 1024**2
        for _ in range(max(1, args.repeats)):
            record = pipeline.process_event(
                image_path=image, frame=output["frame"], trigger=trigger,
                box=detection["xyxy"] if detection else None, detection=detection,
                sun=output["sun"] if trigger == "sun" else None,
                ground_truth="unknown", detection_seconds=0.0,
            )
            event_samples.append(record)
            timings = record.get("timing_seconds", {})
            vlm_times.append(float(timings.get("vlm", 0.0)))
            handover_times.append(float(timings.get("handover", 0.0)))
            vlm_statuses.append(str((record.get("vlm") or {}).get("validation_status", "not_run")))
            if record.get("llm") is not None:
                llm_times.append(float(timings.get("llm", 0.0)))
                llm_statuses.append(str(record["llm"].get("validation_status", "unknown")))
            else:
                llm_statuses.append("not_run_vlm_invalid")
        results["stages"]["vlm"] = {
            "mean_seconds": sum(vlm_times) / len(vlm_times) if vlm_times else None,
            "samples_seconds": vlm_times, "validation_statuses": vlm_statuses,
        }
        results["stages"]["handover"] = {
            "mean_seconds": sum(handover_times) / len(handover_times) if handover_times else None,
            "samples_seconds": handover_times,
        }
        results["stages"]["llm"] = {
            "status": "measured" if llm_times else "skipped_vlm_invalid",
            "mean_seconds": sum(llm_times) / len(llm_times) if llm_times else None,
            "samples_seconds": llm_times, "validation_statuses": llm_statuses,
        }
        results["event_statuses"] = [
            {"request_id": record.get("request_id"),
             "vlm": (record.get("vlm") or {}).get("validation_status", "not_run"),
             "llm": (record.get("llm") or {}).get("validation_status", "not_run"),
             "error": record.get("error", "")}
            for record in event_samples
        ]
        results["event_rss_delta_mb"] = process.memory_info().rss / 1024**2 - event_rss_before
        results["rss_mb"] = process.memory_info().rss / 1024**2
        results["weights"] = pipeline.detector.weights_used
        outdir = Path(args.output_dir).expanduser().resolve() if args.output_dir else new_run_dir(ROOT / "results")
        outdir.mkdir(parents=True, exist_ok=True)
        (outdir / "benchmark.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
        print(json.dumps(results, indent=2))
        print(f"Benchmark saved: {outdir / 'benchmark.json'}")
        return 0
    return 1


def main() -> None:
    args = make_parser().parse_args()
    try:
        code = run_cli(args)
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc
    raise SystemExit(code)


if __name__ == "__main__":
    main()
