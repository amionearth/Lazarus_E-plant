import numpy as np
from scipy import signal
from typing import Tuple

def apply_voice_effects(
    samples: np.ndarray,
    samplerate: int,
    pitch_semitones: float = 0.0,
    kid_mode: bool = False,
    volume: float = 1.0
) -> Tuple[np.ndarray, int]:
    """
    Applies real-time audio DSP transformations including Kid Voice modeling,
    pitch shifting, child vocal-tract formant scaling, and volume normalization.
    """
    if len(samples) == 0:
        return samples, samplerate

    samples = np.asarray(samples, dtype=np.float32)

    # 1. Kid Voice Modulation
    # If kid_mode is active, apply a natural child vocal pitch shift (+4.5 semitones)
    effective_pitch = float(pitch_semitones)
    if kid_mode:
        effective_pitch += 4.5

    # 2. Pitch shifting & Formant transposition
    if abs(effective_pitch) > 0.05:
        # pitch factor: 2^(semitones / 12)
        pitch_factor = 2.0 ** (effective_pitch / 12.0)
        
        # Resample to shift fundamental pitch and vocal tract formants
        new_length = int(len(samples) / pitch_factor)
        if new_length > 100:
            resampled = signal.resample(samples, new_length)
            samples = resampled.astype(np.float32)

    # 3. Child Vocal Tract Brilliance (Treble presence filter for kid resonance)
    if kid_mode:
        try:
            # Subtle high-shelf boost around 3 kHz for crisp child articulation
            sos = signal.butter(2, min(0.45, 3000.0 / (samplerate / 2.0)), btype='highpass', output='sos')
            highs = signal.sosfilt(sos, samples)
            samples = samples * 0.85 + highs * 0.35
        except Exception:
            pass

    # 4. Volume Adjustment
    if volume != 1.0:
        samples = samples * max(0.0, float(volume))

    # 5. Soft-peak limiter to prevent audio clipping distortion
    max_val = np.max(np.abs(samples)) if len(samples) > 0 else 0.0
    if max_val > 0.95:
        samples = (samples / max_val) * 0.95

    return samples, samplerate
