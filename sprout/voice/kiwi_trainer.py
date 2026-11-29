import os
import sys
import time
from pathlib import Path
from typing import Dict, Any, List
import numpy as np
import torch
import torch.nn as nn
import soundfile as sf
import openwakeword.utils as oww_utils

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


class TemporalKiwiCNN(nn.Module):
    """
    Temporal 1D Convolutional Neural Network specifically designed for openWakeWord.
    Discriminates the distinctive phonetic formant transition of 'KIWI' ([k] -> [i] -> [w] -> [i])
    across the 16 time frames while strictly rejecting high background noise, room acoustics,
    and conversational English speech in all sliding window phases.
    """
    def __init__(self):
        super().__init__()
        # Input: [batch, 16, 96] -> Transposed to [batch, 96, 16]
        self.conv1 = nn.Conv1d(in_channels=96, out_channels=64, kernel_size=3, padding=1)
        self.bn1 = nn.BatchNorm1d(64)
        self.relu = nn.ReLU()
        self.drop1 = nn.Dropout(0.1)

        self.conv2 = nn.Conv1d(in_channels=64, out_channels=32, kernel_size=3, padding=1)
        self.bn2 = nn.BatchNorm1d(32)
        self.drop2 = nn.Dropout(0.1)

        self.conv3 = nn.Conv1d(in_channels=32, out_channels=16, kernel_size=3, padding=1)
        self.pool = nn.AdaptiveAvgPool1d(4)  # [batch, 16, 4] = 64

        self.fc1 = nn.Linear(16 * 4, 32)
        self.drop3 = nn.Dropout(0.1)
        self.fc2 = nn.Linear(32, 1)
        self.sigmoid = nn.Sigmoid()

    def forward(self, x):
        # x: [batch, 16, 96]
        x_t = x.transpose(1, 2)  # [batch, 96, 16]
        h = self.drop1(self.relu(self.bn1(self.conv1(x_t))))
        h = self.drop2(self.relu(self.bn2(self.conv2(h))))
        h = self.relu(self.conv3(h))
        p = self.pool(h)
        flat = p.flatten(1)  # [batch, 64]
        h_fc = self.drop3(self.relu(self.fc1(flat)))
        out = self.sigmoid(self.fc2(h_fc))
        return out


def load_audio_16k(path: Path) -> np.ndarray:
    """Loads an audio file as mono 16kHz int16."""
    data, sr = sf.read(str(path), dtype="int16")
    if len(data.shape) > 1 and data.shape[1] > 1:
        data = data.mean(axis=1).astype(np.int16)
    if sr != 16000:
        import scipy.signal
        target_len = int(len(data) * (16000.0 / sr))
        data = scipy.signal.resample(data.astype(np.float32), target_len).astype(np.int16)
    return data


def extract_sliding_negative_windows(path: Path, window_len: int = 32000, step: int = 1280) -> List[np.ndarray]:
    """Extracts all sliding 2-second windows across a negative audio file (step = 80ms)."""
    try:
        data = load_audio_16k(path)
        pad_len = 16000
        padded = np.zeros(len(data) + pad_len * 2, dtype=np.int16)
        padded[pad_len:pad_len + len(data)] = data

        windows = []
        for offset in range(0, len(padded) - window_len + 1, step):
            windows.append(padded[offset:offset + window_len])
        return windows
    except Exception:
        return []


def extract_positive_windows(path: Path, window_len: int = 32000) -> List[np.ndarray]:
    """Extracts well-centered windows for positive 'KIWI' audio."""
    try:
        data = load_audio_16k(path)
        data_len = len(data)
        windows = []

        if data_len < window_len:
            pad = np.zeros(window_len, dtype=np.int16)
            pad[:data_len] = data
            windows.append(pad)

            # Center align
            mid = (window_len - data_len) // 2
            pad_mid = np.zeros(window_len, dtype=np.int16)
            pad_mid[mid:mid + data_len] = data
            windows.append(pad_mid)

            # Small jitter shifts
            if mid > 1600:
                pad_left = np.zeros(window_len, dtype=np.int16)
                pad_left[mid - 1600:mid - 1600 + data_len] = data
                windows.append(pad_left)

                pad_right = np.zeros(window_len, dtype=np.int16)
                pad_right[mid + 1600:mid + 1600 + data_len] = data
                windows.append(pad_right)
        else:
            windows.append(data[:window_len])
            if data_len >= window_len + 1600:
                windows.append(data[1600:window_len + 1600])
            if data_len >= window_len + 3200:
                windows.append(data[3200:window_len + 3200])

        return windows
    except Exception:
        return []


def generate_negative_audio_dataset() -> List[np.ndarray]:
    """
    Generates diverse negative audio:
    1. Synthesized common conversational words & phrases (Piper TTS)
    2. High-energy background noise bursts (white noise, pink noise, clicks, claps)
    3. Low ambient room noise, fan hums, and silence
    """
    neg_audio = []
    rng = np.random.RandomState(42)

    # 1. High background noise bursts
    for _ in range(50):
        loudness = rng.uniform(3000, 24000)
        noise = (rng.randn(32000) * loudness).clip(-32768, 32767).astype(np.int16)
        neg_audio.append(noise)

    # 2. Impulsive clicks, claps, taps
    for _ in range(40):
        impulse = np.zeros(32000, dtype=np.int16)
        num_clicks = rng.randint(2, 10)
        for _ in range(num_clicks):
            pos = rng.randint(1000, 31000)
            impulse[pos:pos + 400] = (rng.randn(400) * rng.uniform(10000, 30000)).clip(-32768, 32767).astype(np.int16)
        neg_audio.append(impulse)

    # 3. Ambient fan hums and low frequency noise
    t = np.linspace(0, 2.0, 32000, endpoint=False)
    for f in [50, 60, 100, 120, 240, 480]:
        hum = (np.sin(2 * np.pi * f * t) * 6000 + rng.randn(32000) * 800).clip(-32768, 32767).astype(np.int16)
        neg_audio.append(hum)

    # 4. Synthesized negative speech
    synth_dir = ROOT / "data" / "kiwi_dataset" / "negative_synth"
    synth_dir.mkdir(parents=True, exist_ok=True)

    negative_words = [
        "thank you", "thanks", "beat", "going to beat", "i am going to beat",
        "hello", "sprout", "robot", "computer", "testing", "microphone",
        "start", "stop", "record", "listen", "system", "plant", "green",
        "voice", "audio", "sound", "volume", "device", "windows", "python",
        "model", "machine", "one", "two", "three", "four", "five", "yes",
        "no", "okay", "turn it off", "what time is it", "who are you",
        "can you hear me", "alexa", "siri", "google", "hey sprout",
        "good morning", "good evening", "how are you", "what is this",
        "please", "welcome", "repeat", "continue", "faster", "slower"
    ]

    try:
        from engines.tts.piper import PiperTTS
        piper = PiperTTS()
        if piper.is_ready():
            for w in negative_words:
                out_p = synth_dir / f"neg_{w.replace(' ', '_')}.wav"
                if not out_p.exists():
                    try:
                        piper.generate(w, str(out_p))
                    except Exception:
                        pass
    except Exception as e:
        print(f"Piper negative synthesis notice: {e}")

    # Read all negative synth files with sliding windows
    for f in synth_dir.glob("*.wav"):
        neg_audio.extend(extract_sliding_negative_windows(f, step=2560))

    return neg_audio


def train_and_export_kiwi(
    positive_dir: Path = ROOT / "data" / "kiwi_dataset" / "positive",
    negative_dir: Path = ROOT / "data" / "kiwi_dataset" / "negative",
    output_onnx_path: Path = ROOT / "models" / "kiwi.onnx",
    epochs: int = 100,
    lr: float = 0.003
) -> Dict[str, Any]:
    """
    Trains the Temporal Kiwi CNN using sliding-window augmentation across all positive and
    negative clips, ensuring complete rejection of conversational speech and background noise.
    """
    t0 = time.perf_counter()
    pos_files = sorted(list(positive_dir.glob("*.wav")))
    neg_files = sorted(list(negative_dir.glob("*.wav")))

    if not pos_files:
        raise ValueError("No positive 'KIWI' clips found in data/kiwi_dataset/positive. Record clips first.")

    af = oww_utils.AudioFeatures()

    # 1. Collect and augment positive clips
    pos_audio_list = []
    rng = np.random.RandomState(42)
    for f in pos_files:
        windows = extract_positive_windows(f)
        pos_audio_list.extend(windows)
        for w in windows:
            scaled_down = (w.astype(np.float32) * 0.75).clip(-32768, 32767).astype(np.int16)
            scaled_up = (w.astype(np.float32) * 1.25).clip(-32768, 32767).astype(np.int16)
            noisy = (w.astype(np.float32) + rng.randn(len(w)) * 400).clip(-32768, 32767).astype(np.int16)
            pos_audio_list.extend([scaled_down, scaled_up, noisy])

    # 2. Collect negative clips using sliding windows (step = 1280 samples / 80ms)
    neg_audio_list = []
    for f in neg_files:
        windows = extract_sliding_negative_windows(f, step=1280)
        neg_audio_list.extend(windows)

    # Add diverse noise & speech dataset
    generated_negatives = generate_negative_audio_dataset()
    neg_audio_list.extend(generated_negatives)

    print(f"Audio chunks: Positives = {len(pos_audio_list)}, Negatives = {len(neg_audio_list)}")

    pos_batch = np.stack(pos_audio_list, axis=0)
    neg_batch = np.stack(neg_audio_list, axis=0)

    # 3. Compute openWakeWord embeddings
    # Process in batches of 256 for fast embedding extraction
    def batch_embed(clips: np.ndarray, b_size: int = 256) -> np.ndarray:
        out = []
        for i in range(0, len(clips), b_size):
            out.append(af.embed_clips(clips[i:i + b_size]))
        return np.concatenate(out, axis=0)

    pos_emb = batch_embed(pos_batch)  # [N_pos, 16, 96]
    neg_emb = batch_embed(neg_batch)  # [N_neg, 16, 96]

    print(f"Embedding tensors: Pos = {pos_emb.shape}, Neg = {neg_emb.shape}")

    X = np.concatenate([pos_emb, neg_emb], axis=0).astype(np.float32)
    y = np.concatenate([
        np.ones((len(pos_emb), 1), dtype=np.float32),
        np.zeros((len(neg_emb), 1), dtype=np.float32)
    ], axis=0)

    # 4. Train Temporal CNN with Hard Negative Mining
    torch.manual_seed(42)
    model = TemporalKiwiCNN()
    optimizer = torch.optim.AdamW(model.parameters(), lr=lr, weight_decay=1e-3)
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=epochs, eta_min=1e-4)

    criterion = nn.BCELoss(reduction="none")
    X_t = torch.from_numpy(X)
    y_t = torch.from_numpy(y)

    sample_weights = torch.ones_like(y_t)
    sample_weights[y_t == 0] = 2.0  # Penalize false alarms heavily

    dataset = torch.utils.data.TensorDataset(X_t, y_t, sample_weights)
    loader = torch.utils.data.DataLoader(dataset, batch_size=64, shuffle=True)

    model.train()
    for epoch in range(epochs):
        for bx, by, bw in loader:
            optimizer.zero_grad()
            out = model(bx)
            raw_loss = criterion(out, by)
            loss = (raw_loss * bw).mean()
            loss.backward()
            optimizer.step()
        scheduler.step()

        # Hard negative mining check at epoch 50
        if epoch == 50:
            model.eval()
            with torch.no_grad():
                neg_preds = model(torch.from_numpy(neg_emb.astype(np.float32))).squeeze()
                hard_mask = (neg_preds > 0.05).numpy()
                if np.any(hard_mask):
                    neg_indices = np.where(y.flatten() == 0)[0]
                    hard_indices = neg_indices[hard_mask]
                    sample_weights[hard_indices] = 5.0
                    dataset = torch.utils.data.TensorDataset(X_t, y_t, sample_weights)
                    loader = torch.utils.data.DataLoader(dataset, batch_size=64, shuffle=True)
            model.train()

    model.eval()

    # 5. Export to models/kiwi.onnx
    output_onnx_path.parent.mkdir(parents=True, exist_ok=True)
    dummy_input = torch.randn(1, 16, 96, dtype=torch.float32)
    torch.onnx.export(
        model,
        dummy_input,
        str(output_onnx_path),
        input_names=["x.1"],
        output_names=["output"],
        dynamic_axes={"x.1": {0: "batch"}, "output": {0: "batch"}},
        opset_version=18
    )

    elapsed = round(time.perf_counter() - t0, 2)
    return {
        "ok": True,
        "model_path": str(output_onnx_path),
        "model_file": output_onnx_path.name,
        "positive_clips": len(pos_files),
        "negative_clips": len(neg_files),
        "positive_samples": len(pos_emb),
        "negative_samples": len(neg_emb),
        "training_time_s": elapsed
    }


if __name__ == "__main__":
    print("Starting Deep Sliding-Window Kiwi Wake Word Training...")
    res = train_and_export_kiwi()
    print("Training finished successfully!")
    print(f"Positive samples: {res['positive_samples']}, Negative samples: {res['negative_samples']}")
    print(f"Time: {res['training_time_s']}s")
