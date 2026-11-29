from pathlib import Path
import time
import psutil
import os
import numpy as np
import soundfile as sf
from typing import Dict, Any, List, Union
from sprout.voice.engines.tts.base import TTSEngine

ROOT = Path(__file__).resolve().parents[2]

class KokoroTTS(TTSEngine):
    VOICES = [
        "af_heart", "af_bella", "af_nicole", "af_aoede", "af_kore", "af_sarah", "af_sky",
        "am_adam", "am_michael", "am_fenrir", "am_puck", "am_echo", "am_eric", "am_liam", "am_onyx",
        "bf_alice", "bf_emma", "bf_isabella", "bm_george", "bm_lewis", "bm_daniel"
    ]

    def __init__(self, model_path: str = "models/kokoro-v1.0.onnx", voices_path: str = "models/voices-v1.0.bin"):
        self.model_path = ROOT / model_path if not Path(model_path).is_absolute() else Path(model_path)
        self.voices_path = ROOT / voices_path if not Path(voices_path).is_absolute() else Path(voices_path)
        self.kokoro = None

    def is_installed(self) -> bool:
        try:
            import kokoro_onnx
            return True
        except ImportError:
            return False

    def is_ready(self) -> bool:
        return self.is_installed() and self.model_path.exists() and self.voices_path.exists()

    def get_status(self) -> Dict[str, Any]:
        return {
            "engine": "kokoro",
            "name": "Kokoro-82M ONNX",
            "installed": self.is_installed(),
            "model_path": str(self.model_path.relative_to(ROOT) if self.model_path.is_relative_to(ROOT) else self.model_path),
            "voices_path": str(self.voices_path.relative_to(ROOT) if self.voices_path.is_relative_to(ROOT) else self.voices_path),
            "model_exists": self.model_path.exists(),
            "voices_exists": self.voices_path.exists(),
            "ready": self.is_ready(),
            "loaded": self.kokoro is not None,
            "supports_pitch": False,
            "pitch_note": "Kokoro ONNX does not natively support pitch shift; software DSP pitch shifting is applied if specified.",
            "voices": self.VOICES
        }

    def load(self) -> None:
        if not self.is_ready():
            raise FileNotFoundError(
                f"Kokoro model files missing. Ensure '{self.model_path.name}' and '{self.voices_path.name}' "
                "are placed in the models directory."
            )
        from kokoro_onnx import Kokoro
        self.kokoro = Kokoro(str(self.model_path), str(self.voices_path))

    def unload(self) -> None:
        self.kokoro = None

    def get_voices(self) -> List[str]:
        return self.VOICES

    def generate(self, text: str, out_path: Union[str, Path], voice: str = "af_heart",
                 speed: float = 1.0, pitch: float = 0.0, volume: float = 1.0,
                 kid_mode: bool = False) -> Dict[str, Any]:
        if not text.strip():
            raise ValueError("Input text cannot be empty")
        if not self.is_ready():
            raise FileNotFoundError("Kokoro model files not found. Please download them first.")

        if self.kokoro is None:
            self.load()

        selected_voice = voice if voice in self.VOICES else "af_heart"
        effective_speed = float(speed) * (1.15 if kid_mode else 1.0)
        t0 = time.perf_counter()
        process = psutil.Process(os.getpid())
        ram_before = process.memory_info().rss / (1024 * 1024)

        samples, rate = self.kokoro.create(
            text=text.strip(),
            voice=selected_voice,
            speed=effective_speed,
            lang="en-us"
        )
        elapsed = time.perf_counter() - t0

        from sprout.voice.engines.tts.voice_effects import apply_voice_effects
        samples, rate = apply_voice_effects(
            samples=samples,
            samplerate=rate,
            pitch_semitones=pitch,
            kid_mode=kid_mode,
            volume=volume
        )

        out_path = Path(out_path)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        sf.write(str(out_path), samples, rate)

        audio_duration = len(samples) / rate
        rtf = elapsed / audio_duration if audio_duration > 0 else 0.0
        ram_after = process.memory_info().rss / (1024 * 1024)

        return {
            "success": True,
            "out_path": str(out_path),
            "text": text,
            "voice": selected_voice,
            "kid_mode": kid_mode,
            "sample_rate": rate,
            "audio_duration": round(audio_duration, 3),
            "generation_time": round(elapsed, 3),
            "rtf": round(rtf, 4),
            "success": True,
            "out_path": str(out_path),
            "text": text,
            "voice": selected_voice,
            "sample_rate": rate,
            "audio_duration": round(audio_duration, 3),
            "generation_time": round(elapsed, 3),
            "rtf": round(rtf, 4),
            "file_size": out_path.stat().st_size,
            "engine": "kokoro",
            "ram_mb": round(ram_after, 1),
            "cpu_percent": round(psutil.cpu_percent(interval=None), 1)
        }
