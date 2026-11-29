import os
from pathlib import Path
import time
from typing import Dict, Any, Optional, List
import numpy as np
from sprout.voice.engines.wakeword.base import WakeWordEngine

class PorcupineEngine(WakeWordEngine):
    def __init__(self, access_key: Optional[str] = None, keyword_path: Optional[str] = None,
                 keyword: str = "kiwi", sensitivity: float = 0.5):
        self.access_key = access_key or os.getenv("PICOVOICE_ACCESS_KEY", "").strip()
        self.keyword_path = Path(keyword_path) if keyword_path else None
        self.keyword = keyword.lower()
        self.sensitivity = float(sensitivity)
        self.porcupine = None
        self.frame_length = 512
        self.sample_rate = 16000

    def is_configured(self) -> bool:
        return bool(self.access_key)

    def is_ready(self) -> bool:
        if not self.access_key:
            return False
        if self.keyword_path and not self.keyword_path.exists():
            return False
        return True

    def get_status(self) -> Dict[str, Any]:
        has_key = bool(self.access_key)
        masked_key = (self.access_key[:4] + "..." + self.access_key[-4:]) if len(self.access_key) >= 8 else ("Set" if has_key else "Missing")
        has_custom_ppn = bool(self.keyword_path and self.keyword_path.exists())
        return {
            "engine": "porcupine",
            "access_key_configured": has_key,
            "access_key_masked": masked_key,
            "keyword_path": str(self.keyword_path) if self.keyword_path else None,
            "keyword_exists": has_custom_ppn,
            "keyword_name": self.keyword,
            "sensitivity": self.sensitivity,
            "loaded": self.porcupine is not None,
            "ready": self.is_ready(),
            "notes": "Custom Porcupine models require a .ppn file trained for Windows from console.picovoice.ai"
        }

    def load(self) -> None:
        if not self.access_key:
            raise ValueError("Picovoice AccessKey is missing. Please set PICOVOICE_ACCESS_KEY in .env or settings.")
        
        try:
            import pvporcupine
        except ImportError:
            raise ImportError("pvporcupine is not installed. Run: pip install pvporcupine")

        if self.keyword_path and self.keyword_path.exists():
            self.porcupine = pvporcupine.create(
                access_key=self.access_key,
                keyword_paths=[str(self.keyword_path)],
                sensitivities=[self.sensitivity]
            )
        else:
            # Check if keyword is among standard built-in keywords
            builtin_keywords = list(pvporcupine.KEYWORDS)
            kw = self.keyword if self.keyword in builtin_keywords else "picovoice"
            self.porcupine = pvporcupine.create(
                access_key=self.access_key,
                keywords=[kw],
                sensitivities=[self.sensitivity]
            )
        
        self.frame_length = self.porcupine.frame_length
        self.sample_rate = self.porcupine.sample_rate

    def unload(self) -> None:
        if self.porcupine is not None:
            try:
                self.porcupine.delete()
            except Exception:
                pass
            self.porcupine = None

    def process_frame(self, pcm16: np.ndarray) -> Dict[str, Any]:
        if self.porcupine is None:
            self.load()
            
        t0 = time.perf_counter()
        # Porcupine requires exact frame_length (e.g. 512 samples)
        if len(pcm16) != self.porcupine.frame_length:
            if len(pcm16) > self.porcupine.frame_length:
                chunk = pcm16[:self.porcupine.frame_length]
            else:
                chunk = np.pad(pcm16, (0, self.porcupine.frame_length - len(pcm16)))
        else:
            chunk = pcm16
            
        result = self.porcupine.process(chunk.tolist())
        latency_ms = (time.perf_counter() - t0) * 1000.0
        detected = result >= 0
        
        return {
            "score": 1.0 if detected else 0.0,
            "detected": detected,
            "latency_ms": round(latency_ms, 2),
            "keyword_index": result
        }

    def __del__(self):
        self.unload()
