from pathlib import Path
import time
import wave
import psutil
import os
import soundfile as sf
import numpy as np
from typing import Dict, Any, List, Union, Optional
from sprout.voice.engines.tts.base import TTSEngine

from sprout.core.paths import REPO_ROOT as ROOT

class PiperTTS(TTSEngine):
    def __init__(self, voice_path: Optional[str] = None):
        self.voice_path = Path(voice_path) if voice_path else None
        self.voice = None
        self._current_path = None

    def is_installed(self) -> bool:
        try:
            import piper
            return True
        except ImportError:
            return False

    def get_available_voices(self) -> List[Dict[str, str]]:
        voices = []
        models_dir = ROOT / "models"
        if models_dir.exists():
            for onnx_file in models_dir.glob("*.onnx"):
                json_file = onnx_file.with_name(onnx_file.name + ".json")
                if json_file.exists():
                    voices.append({
                        "name": onnx_file.stem,
                        "path": str(onnx_file.relative_to(ROOT)),
                        "config_path": str(json_file.relative_to(ROOT))
                    })
        return voices

    def is_ready(self) -> bool:
        if not self.is_installed():
            return False
        if self.voice_path and self.voice_path.exists():
            return True
        # Check if any piper model exists in models/
        return len(self.get_available_voices()) > 0

    def get_status(self) -> Dict[str, Any]:
        voices = self.get_available_voices()
        active_path = str(self.voice_path) if self.voice_path else (voices[0]["path"] if voices else None)
        return {
            "engine": "piper",
            "name": "Piper Neural TTS",
            "installed": self.is_installed(),
            "active_voice_path": active_path,
            "ready": self.is_ready(),
            "loaded": self.voice is not None,
            "available_voices": voices,
            "supports_pitch": False,
            "pitch_note": "Piper controls length_scale (speed) and volume natively; pitch shifting is applied via DSP post-processing."
        }

    def load(self, model_path: Optional[Union[str, Path]] = None) -> None:
        if not self.is_installed():
            raise ImportError("piper-tts is not installed. Install via pip install piper-tts")
        
        target = Path(model_path) if model_path else self.voice_path
        if not target or not target.exists():
            available = self.get_available_voices()
            if available:
                target = ROOT / available[0]["path"]
            else:
                raise FileNotFoundError("No Piper voice models (.onnx + .onnx.json) found in models directory.")

        if self.voice is not None and self._current_path == str(target):
            return

        from piper import PiperVoice
        self.voice = PiperVoice.load(str(target))
        self._current_path = str(target)
        self.voice_path = target

    def unload(self) -> None:
        self.voice = None
        self._current_path = None

    def get_voices(self) -> List[str]:
        return [v["name"] for v in self.get_available_voices()]

    def generate(self, text: str, out_path: Union[str, Path], voice: str = "",
                 speed: float = 1.0, pitch: float = 0.0, volume: float = 1.0,
                 kid_mode: bool = False) -> Dict[str, Any]:
        if not text.strip():
            raise ValueError("Input text cannot be empty")

        # If voice specified, find matching file
        target_model = None
        if voice:
            for v in self.get_available_voices():
                if v["name"] == voice or v["path"] == voice:
                    target_model = ROOT / v["path"]
                    break

        self.load(target_model)

        from piper.config import SynthesisConfig
        # In piper: length_scale < 1.0 is faster speech, > 1.0 is slower
        effective_speed = speed * (1.15 if kid_mode else 1.0)
        length_scale = (1.0 / max(0.1, float(effective_speed))) if effective_speed > 0 else 1.0
        syn_config = SynthesisConfig(
            length_scale=length_scale,
            volume=float(volume)
        )

        out_path = Path(out_path)
        out_path.parent.mkdir(parents=True, exist_ok=True)

        t0 = time.perf_counter()
        process = psutil.Process(os.getpid())

        with wave.open(str(out_path), "wb") as wav_file:
            self.voice.synthesize_wav(text.strip(), wav_file, syn_config=syn_config)

        elapsed = time.perf_counter() - t0

        # Read back synthesized WAV and apply Kid Voice / DSP effects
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
            "voice": self.voice_path.stem if self.voice_path else "default",
            "kid_mode": kid_mode,
            "sample_rate": sr,
            "audio_duration": round(audio_duration, 3),
            "generation_time": round(elapsed, 3),
            "rtf": round(rtf, 4),
            "file_size": out_path.stat().st_size,
            "engine": "piper",
            "ram_mb": round(ram_after, 1),
            "cpu_percent": round(psutil.cpu_percent(interval=None), 1)
        }
