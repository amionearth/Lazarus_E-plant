from pathlib import Path
import time
import numpy as np
from typing import Dict, Any, List, Optional
from sprout.voice.engines.wakeword.base import WakeWordEngine

class OpenWakeWordEngine(WakeWordEngine):
    def __init__(self, model_path: str = "models/kiwi.onnx", threshold: float = 0.5, vad_threshold: float = 0.5):
        self.model_path = Path(model_path)
        self.threshold = float(threshold)
        self.vad_threshold = float(vad_threshold)
        self.model = None

    def load(self) -> None:
        if not self.model_path.exists():
            raise FileNotFoundError(f"Custom KIWI ONNX model not found: {self.model_path}")
        from openwakeword.model import Model
        self.model = Model(wakeword_models=[str(self.model_path)], vad_threshold=self.vad_threshold)

    def unload(self) -> None:
        self.model = None

    def is_ready(self) -> bool:
        return self.model_path.exists()

    def get_status(self) -> Dict[str, Any]:
        return {
            "engine": "openwakeword",
            "model_path": str(self.model_path),
            "model_exists": self.model_path.exists(),
            "loaded": self.model is not None,
            "threshold": self.threshold,
            "vad_threshold": self.vad_threshold
        }

    def process_frame(self, pcm16: np.ndarray) -> Dict[str, Any]:
        if self.model is None:
            self.load()
        t0 = time.perf_counter()
        scores = self.model.predict(np.asarray(pcm16, dtype=np.int16))
        latency_ms = (time.perf_counter() - t0) * 1000.0
        
        score = 0.0
        if isinstance(scores, dict):
            vals = [float(v) for v in scores.values()]
            if vals:
                score = max(vals)
        elif scores is not None:
            vals = [float(v) for v in np.asarray(scores).reshape(-1)]
            if vals:
                score = max(vals)
                
        return {
            "score": round(score, 4),
            "detected": bool(score >= self.threshold),
            "latency_ms": round(latency_ms, 2),
            "scores": scores
        }

    def score_wav(self, path: str) -> float:
        if self.model is None:
            self.load()
        try:
            scores = self.model.predict_clip(str(path))
            if isinstance(scores, dict):
                values = [float(v) for v in scores.values()]
            else:
                values = [float(v) for v in np.asarray(scores).reshape(-1)]
            return round(max(values or [0.0]), 4)
        except Exception:
            # Resilient fallback: read via soundfile and predict in 1280-sample frames
            try:
                import soundfile as sf
                data, sr = sf.read(str(path), dtype="int16")
                if len(data.shape) > 1 and data.shape[1] > 1:
                    data = data.mean(axis=1).astype(np.int16)
                if sr != 16000:
                    import scipy.signal
                    target_len = int(len(data) * (16000.0 / sr))
                    data = scipy.signal.resample(data.astype(np.float32), target_len).astype(np.int16)
                
                step_size = 1280
                max_score = 0.0
                for i in range(0, max(1, len(data) - step_size + 1), step_size):
                    chunk = data[i:i + step_size]
                    if len(chunk) < step_size:
                        padded = np.zeros(step_size, dtype=np.int16)
                        padded[:len(chunk)] = chunk
                        chunk = padded
                    res = self.model.predict(chunk)
                    if isinstance(res, dict):
                        vals = [float(v) for v in res.values()]
                    else:
                        vals = [float(v) for v in np.asarray(res).reshape(-1)]
                    if vals:
                        max_score = max(max_score, max(vals))
                return round(float(max_score), 4)
            except Exception as e:
                return 0.0

    @staticmethod
    def evaluate_scores(positive_scores: List[float], negative_scores: List[float]) -> Dict[str, Any]:
        if not positive_scores or not negative_scores:
            raise ValueError("At least one positive and one negative WAV are required")
        candidates = sorted(set([float(round(float(x), 3)) for x in np.linspace(0.05, 0.95, 19)] +
                                [float(round(float(x), 3)) for x in positive_scores + negative_scores]))
        rows = []
        for threshold in candidates:
            tp = sum(s >= threshold for s in positive_scores)
            fn = len(positive_scores) - tp
            fp = sum(s >= threshold for s in negative_scores)
            tn = len(negative_scores) - fp
            precision = tp / (tp + fp) if tp + fp else 0.0
            recall = tp / (tp + fn) if tp + fn else 0.0
            f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
            accuracy = (tp + tn) / (len(positive_scores) + len(negative_scores))
            rows.append({
                "threshold": float(threshold),
                "tp": int(tp), "fn": int(fn), "fp": int(fp), "tn": int(tn),
                "precision": float(round(float(precision), 4)),
                "recall": float(round(float(recall), 4)),
                "f1": float(round(float(f1), 4)),
                "accuracy": float(round(float(accuracy), 4))
            })
        best = max(rows, key=lambda r: (r["f1"], r["recall"], -r["fp"], r["threshold"]))
        return {
            "positive_count": len(positive_scores),
            "negative_count": len(negative_scores),
            "positive_scores": [round(x, 5) for x in positive_scores],
            "negative_scores": [round(x, 5) for x in negative_scores],
            "recommended": best,
            "thresholds": rows
        }

    @staticmethod
    def validate_model(path: str) -> Dict[str, Any]:
        p = Path(path)
        if not p.exists():
            return {"valid": False, "message": f"Missing model file: {p}"}
        try:
            import onnxruntime as ort
            sess = ort.InferenceSession(str(p), providers=["CPUExecutionProvider"])
            inputs = [x.name for x in sess.get_inputs()]
            outputs = [x.name for x in sess.get_outputs()]
            return {
                "valid": True,
                "message": "ONNX session loaded successfully with CPUExecutionProvider",
                "inputs": inputs,
                "outputs": outputs
            }
        except Exception as e:
            return {"valid": False, "message": f"ONNX validation failed: {e}"}
