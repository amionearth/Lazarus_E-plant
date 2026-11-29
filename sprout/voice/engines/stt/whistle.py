from pathlib import Path
import time
import soundfile as sf
import numpy as np
from typing import Dict, Any, Union
from sprout.voice.engines.stt.base import STTEngine

class WhistleSTT(STTEngine):
    def __init__(self, language: str = "en"):
        self.language = language
        self.is_loaded = False
        self._engine = None

    def load(self) -> None:
        try:
            import cactus
            # Trigger cactus model initialization if not already loaded
            if hasattr(cactus, "_shared_model"):
                self._engine = cactus._shared_model()
            self.is_loaded = True
        except Exception as e:
            raise RuntimeError(f"Failed to initialize Cactus Whistle STT: {e}")

    def unload(self) -> None:
        self._engine = None
        self.is_loaded = False

    def is_ready(self) -> bool:
        try:
            import cactus
            return True
        except ImportError:
            return False

    def get_status(self) -> Dict[str, Any]:
        return {
            "engine": "whistle",
            "name": "Cactus Compute Whistle",
            "language": self.language,
            "installed": self.is_ready(),
            "loaded": self.is_loaded
        }

    def transcribe(self, audio_path: Union[str, Path]) -> Dict[str, Any]:
        path = Path(audio_path)
        if not path.exists():
            raise FileNotFoundError(f"Audio file not found: {path}")

        # Ensure standard 16 kHz mono PCM WAV format for Cactus Whistle
        try:
            data, sr = sf.read(str(path))
            needs_rewrite = False
            if len(data.shape) > 1 and data.shape[1] > 1:
                data = data.mean(axis=1)
                needs_rewrite = True
            if sr != 16000:
                import scipy.signal
                target_len = int(len(data) * (16000.0 / sr))
                data = scipy.signal.resample(data.astype(np.float32), target_len)
                sr = 16000
                needs_rewrite = True
            if needs_rewrite:
                sf.write(str(path), data.astype(np.float32), 16000)
        except Exception:
            pass

        info = sf.info(str(path))
        audio_duration = info.duration
        samplerate = info.samplerate

        t0 = time.perf_counter()
        import cactus
        result = cactus.transcribe(str(path), language=self.language)
        elapsed = time.perf_counter() - t0

        if isinstance(result, dict):
            text = result.get("text", "").strip()
            details = result
        else:
            text = str(result).strip()
            details = {"text": text}

        self.is_loaded = True
        return {
            "text": text,
            "audio_duration": round(audio_duration, 3),
            "sample_rate": samplerate,
            "processing_time": round(elapsed, 3),
            "rtf": round(elapsed / audio_duration, 4) if audio_duration > 0 else 0.0,
            "engine": "whistle",
            "details": details
        }
