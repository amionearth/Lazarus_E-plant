from pathlib import Path
import time
import os
import psutil
import soundfile as sf
from typing import Dict, Any, List, Union, Optional
from sprout.voice.engines.tts.base import TTSEngine

ROOT = Path(__file__).resolve().parents[2]

class TinyVocaTTS(TTSEngine):
    """
    TinyVoca ultra-lightweight text-to-speech engine (4.5M parameters).
    Repository: https://github.com/n4ze3m/tiny-voca
    Weights: https://huggingface.co/n4ze3m/tiny-voca
    Phonemizer: https://github.com/n4ze3m/dizione
    """
    VOICES = ["F2", "M2"]

    def __init__(self, checkpoint_path: str = "models/tiny-voca.pt"):
        self.checkpoint_path = ROOT / checkpoint_path if not Path(checkpoint_path).is_absolute() else Path(checkpoint_path)
        self.is_loaded = False

    def is_installed(self) -> bool:
        try:
            import tiny_voca
            return True
        except ImportError:
            return False

    def is_ready(self) -> bool:
        return self.is_installed() and self.checkpoint_path.exists()

    def get_status(self) -> Dict[str, Any]:
        installed = self.is_installed()
        ready = self.is_ready()
        return {
            "engine": "tinyvoca",
            "name": "TinyVoca (4.5M DSP TTS)",
            "installed": installed,
            "ready": ready,
            "checkpoint_path": str(self.checkpoint_path.relative_to(ROOT) if self.checkpoint_path.is_relative_to(ROOT) else self.checkpoint_path),
            "checkpoint_exists": self.checkpoint_path.exists(),
            "voices": self.VOICES,
            "install_guide": (
                "To install TinyVoca:\n"
                "1. Run: pip install git+https://github.com/n4ze3m/dizione git+https://github.com/n4ze3m/tiny-voca\n"
                "2. Download weights from Hugging Face: huggingface-cli download n4ze3m/tiny-voca --local-dir models/tiny-voca\n"
                "3. Set DIZIONE_DATA=models/tiny-voca/phonemizer"
            )
        }

    def load(self) -> None:
        if not self.is_installed():
            raise ImportError(
                "TinyVoca is not installed. Install via:\n"
                "pip install git+https://github.com/n4ze3m/dizione git+https://github.com/n4ze3m/tiny-voca"
            )
        if not self.checkpoint_path.exists():
            raise FileNotFoundError(
                f"TinyVoca checkpoint not found: {self.checkpoint_path}. "
                "Download weights from https://huggingface.co/n4ze3m/tiny-voca"
            )
        self.is_loaded = True

    def unload(self) -> None:
        self.is_loaded = False

    def get_voices(self) -> List[str]:
        return self.VOICES

    def generate(self, text: str, out_path: Union[str, Path], voice: str = "F2",
                 speed: float = 1.0, pitch: float = 0.0, volume: float = 1.0,
                 kid_mode: bool = False) -> Dict[str, Any]:
        if not text.strip():
            raise ValueError("Input text cannot be empty")
        if not self.is_ready():
            raise RuntimeError(
                "TinyVoca is not ready. Required packages (tiny-voca, dizione) or weights (models/tiny-voca.pt) "
                "are missing. To install, run .\\scripts\\install_tinyvoca.ps1, or select Piper / Kokoro."
            )

        selected_voice = voice if voice in self.VOICES else "F2"
        out_path = Path(out_path)
        out_path.parent.mkdir(parents=True, exist_ok=True)

        t0 = time.perf_counter()
        process = psutil.Process(os.getpid())

        from tiny_voca.infer import speak_text
        speak_text(
            text=text.strip(),
            checkpoint=str(self.checkpoint_path),
            voice=selected_voice,
            output_path=str(out_path)
        )
        elapsed = time.perf_counter() - t0

        samples, sr = sf.read(str(out_path), dtype="float32")
        from sprout.voice.engines.tts.voice_effects import apply_voice_effects
        samples, sr = apply_voice_effects(
            samples=samples,
            samplerate=sr,
            pitch_semitones=pitch,
            kid_mode=kid_mode,
            volume=volume
        )
        sf.write(str(out_path), samples, sr)

        audio_duration = len(samples) / sr
        rtf = elapsed / audio_duration if audio_duration > 0 else 0.0
        ram_after = process.memory_info().rss / (1024 * 1024)

        return {
            "success": True,
            "out_path": str(out_path),
            "text": text,
            "voice": selected_voice,
            "kid_mode": kid_mode,
            "sample_rate": sr,
            "audio_duration": round(audio_duration, 3),
            "generation_time": round(elapsed, 3),
            "rtf": round(rtf, 4),
            "out_path": str(out_path),
            "text": text,
            "voice": selected_voice,
            "sample_rate": rate,
            "audio_duration": round(audio_duration, 3),
            "generation_time": round(elapsed, 3),
            "rtf": round(rtf, 4),
            "file_size": out_path.stat().st_size,
            "engine": "tinyvoca",
            "ram_mb": round(ram_after, 1),
            "cpu_percent": round(psutil.cpu_percent(interval=None), 1)
        }
