import threading
import time
import math
import wave
from pathlib import Path
from typing import Optional, Dict, Any, List
import numpy as np
import sounddevice as sd
import soundfile as sf
import torch
import scipy.signal as scipy_signal

from backend.websocket_manager import manager
from backend.database import add_detection, add_recording, add_transcription
from backend.device_manager import DeviceManager
from engines.wakeword.openwakeword import OpenWakeWordEngine
from engines.wakeword.porcupine import PorcupineEngine
from engines.stt.whistle import WhistleSTT
from engines.tts.kokoro import KokoroTTS
from engines.tts.piper import PiperTTS
from engines.tts.tinyvoca import TinyVocaTTS

ROOT = Path(__file__).resolve().parents[1]

class AudioManager:
    def __init__(self):
        self.lock = threading.Lock()
        self.stream: Optional[sd.InputStream] = None
        self.is_running = False
        self.is_listening = False
        self.pipeline_active = False
        self.pipeline_stage = "IDLE"  # IDLE, LISTENING, WAKE_DETECTED, RECORDING, TRANSCRIBING, SYNTHESIZING, PLAYING, COOLDOWN
        
        # Audio configuration
        self.sample_rate = 16000
        self.hardware_sample_rate = 16000
        self.hardware_channels = 1
        self.chunk_size = 512  # 32ms at 16kHz
        self.selected_device: Optional[int] = None
        
        # VAD
        self.vad_model = None
        self.vad_enabled = True
        self.speech_prob_threshold = 0.5
        self.min_speech_ms = 250
        self.silence_ms = 900
        self.is_speaking = False
        self.speech_start_time = 0.0
        self.last_speech_time = 0.0
        
        # Wake word engines
        self.active_wakeword_engine_name = "openwakeword"
        self.openwakeword_engine: Optional[OpenWakeWordEngine] = None
        self.porcupine_engine: Optional[PorcupineEngine] = None
        self.wake_threshold = 0.70
        self.detection_count = 0
        self.last_detection_timestamp = ""
        self.last_score = 0.0
        self.pause_wake_detection = False
        self.wake_accumulator: List[np.ndarray] = []
        self.wake_consecutive_hits: int = 0
        self.wake_cooldown_until: float = 0.0
        
        # Recording state
        self.is_manual_recording = False
        self.is_pipeline_recording = False
        self.pipeline_speech_detected = False
        self.is_speaker_playing = False
        self.pre_roll_buffer: List[np.ndarray] = []
        self.pre_roll_max_chunks = int((250 / 1000.0) * (self.sample_rate / self.chunk_size))  # ~250ms
        self.recorded_chunks: List[np.ndarray] = []
        self.recording_start_time = 0.0
        self.max_recording_seconds = 8.0
        self.last_recording_info: Dict[str, Any] = {}
        
        # Pipeline STT & TTS engines
        self.stt_engine: Optional[WhistleSTT] = None
        self.tts_kokoro: Optional[KokoroTTS] = None
        self.tts_piper: Optional[PiperTTS] = None
        self.tts_tinyvoca: Optional[TinyVocaTTS] = None
        self.selected_tts = "piper"
        self.cooldown_ms = 1200
        
        # Logging callback
        self.log_fn = None

    def set_logger(self, log_fn):
        self.log_fn = log_fn

    def log(self, component: str, message: str):
        if self.log_fn:
            self.log_fn(component, message)
        else:
            print(f"[{component}] {message}")

    def init_vad(self):
        if self.vad_model is None:
            try:
                import silero_vad
                self.vad_model = silero_vad.load_silero_vad(onnx=True)
                self.log("VAD", "Silero VAD initialized (ONNX runtime).")
            except Exception as e:
                self.log("ERROR", f"Failed to initialize Silero VAD: {e}")

    def get_wakeword_engine(self, engine_name: str, config: Dict[str, Any]):
        ww_cfg = config.get("wakeword", {})
        if engine_name == "porcupine":
            if self.porcupine_engine is None:
                self.porcupine_engine = PorcupineEngine(
                    access_key=None,  # reads from env
                    keyword_path=ww_cfg.get("porcupine_keyword_path", None),
                    keyword=ww_cfg.get("porcupine_keyword", "kiwi"),
                    sensitivity=ww_cfg.get("sensitivity", 0.5)
                )
            return self.porcupine_engine
        else:
            model_path = ROOT / ww_cfg.get("model_path", "models/kiwi.onnx")
            if self.openwakeword_engine is None or str(self.openwakeword_engine.model_path) != str(model_path):
                self.openwakeword_engine = OpenWakeWordEngine(
                    model_path=str(model_path),
                    threshold=ww_cfg.get("threshold", 0.5),
                    vad_threshold=ww_cfg.get("vad_threshold", 0.5)
                )
            return self.openwakeword_engine

    def get_stt(self) -> WhistleSTT:
        if self.stt_engine is None:
            self.stt_engine = WhistleSTT()
        return self.stt_engine

    def get_tts(self, engine_name: str, config: Dict[str, Any]):
        tts_cfg = config.get("tts", {})
        if engine_name == "kokoro":
            if self.tts_kokoro is None:
                self.tts_kokoro = KokoroTTS(
                    model_path=tts_cfg.get("kokoro_model_path", "models/kokoro-v1.0.onnx"),
                    voices_path=tts_cfg.get("kokoro_voices_path", "models/voices-v1.0.bin")
                )
            return self.tts_kokoro
        elif engine_name == "tinyvoca":
            if self.tts_tinyvoca is None:
                self.tts_tinyvoca = TinyVocaTTS(
                    checkpoint_path=tts_cfg.get("tinyvoca_checkpoint", "models/tiny-voca.pt")
                )
            return self.tts_tinyvoca
        else:
            if self.tts_piper is None:
                self.tts_piper = PiperTTS(
                    voice_path=tts_cfg.get("piper_voice_path", None)
                )
            return self.tts_piper

    def start_stream(self, device_index: Optional[int] = None):
        with self.lock:
            if self.stream is not None:
                return

            self.init_vad()
            self.selected_device = device_index

            native_sr = 16000
            native_ch = 1
            dev_name = "Default System Microphone"
            try:
                dev_info = sd.query_devices(self.selected_device, "input")
                native_sr = int(dev_info.get("default_samplerate", 16000))
                native_ch = min(2, max(1, int(dev_info.get("max_input_channels", 1))))
                dev_name = dev_info.get("name", "Default Microphone")
            except Exception:
                pass

            # Auto-negotiate driver sample rate and channels
            actual_sr = 16000
            actual_ch = 1
            try:
                sd.check_input_settings(device=self.selected_device, channels=1, samplerate=16000, dtype="int16")
            except Exception:
                actual_sr = native_sr
                actual_ch = native_ch

            self.hardware_sample_rate = actual_sr
            self.hardware_channels = actual_ch
            block_len = int(self.chunk_size * (actual_sr / 16000.0))

            try:
                self.stream = sd.InputStream(
                    samplerate=actual_sr,
                    channels=actual_ch,
                    dtype="int16",
                    blocksize=block_len,
                    device=self.selected_device,
                    callback=self._audio_callback
                )
                self.stream.start()
                self.is_running = True
                self.log("MIC", f"Microphone opened: {dev_name} ({actual_sr}Hz, {actual_ch}ch -> 16kHz mono).")
                if "bt" in dev_name.lower() or "headset" in dev_name.lower() or "hands-free" in dev_name.lower():
                    self.log("MIC", f"Note: Device '{dev_name}' is active. If no sound is recorded, select 'Microphone Array' from the top dropdown.")
            except Exception as e:
                self.stream = None
                self.is_running = False
                self.log("ERROR", f"Failed to open microphone: {e}")
                raise

    def change_device(self, device_index: Optional[int]) -> Dict[str, Any]:
        with self.lock:
            self.selected_device = device_index
            was_running = self.is_running
            was_listening = self.is_listening
            was_pipeline = self.pipeline_active

        if was_running:
            # Safely close previous stream
            with self.lock:
                if self.stream is not None:
                    try:
                        self.stream.stop()
                        self.stream.close()
                    except Exception:
                        pass
                    self.stream = None
                self.is_running = False

            # Re-open stream on new device
            self.start_stream(device_index)
            self.is_listening = was_listening
            self.pipeline_active = was_pipeline

        dev_name = "Default System Microphone"
        if device_index is not None:
            devices = DeviceManager.get_input_devices()
            for d in devices:
                if d["index"] == device_index:
                    dev_name = d["name"]
                    break

        self.log("MIC", f"Microphone changed to: {dev_name} (Device Index: {device_index}).")
        return {"ok": True, "device_index": device_index, "device_name": dev_name}

    def stop_stream(self):
        with self.lock:
            if self.stream is not None:
                try:
                    self.stream.stop()
                    self.stream.close()
                except Exception:
                    pass
                self.stream = None
            self.is_running = False
            self.is_listening = False
            self.pipeline_active = False
            self.pipeline_stage = "IDLE"
            self.is_manual_recording = False
            self.is_pipeline_recording = False
            self.log("MIC", "Microphone stream closed.")

    def start_listening(self, engine_name: str, config: Dict[str, Any], device_index: Optional[int] = None):
        self.active_wakeword_engine_name = engine_name
        self.wake_threshold = config.get("wakeword", {}).get("threshold", 0.70)
        self.vad_enabled = config.get("vad", {}).get("enabled", True)
        self.speech_prob_threshold = config.get("vad", {}).get("speech_probability", 0.5)
        self.min_speech_ms = config.get("vad", {}).get("min_speech_ms", 250)
        self.silence_ms = config.get("vad", {}).get("silence_ms", 900)

        # Pre-load/verify engine
        engine = self.get_wakeword_engine(engine_name, config)
        if not engine.is_ready():
            err_msg = f"{engine_name} is not ready or model file is missing."
            self.log("WAKE", err_msg)
            raise RuntimeError(err_msg)

        if not self.is_running:
            self.start_stream(device_index)

        self.is_listening = True
        self.pause_wake_detection = False
        self.log("WAKE", f"Listening for wake word using {engine_name}...")

    def stop_listening(self):
        self.is_listening = False
        self.pause_wake_detection = False
        self.log("WAKE", "Wake word listening stopped.")

    def start_pipeline(self, config: Dict[str, Any], device_index: Optional[int] = None):
        ww_engine_name = config.get("wakeword", {}).get("engine", "openwakeword")
        self.selected_tts = config.get("tts", {}).get("engine", "piper")
        self.cooldown_ms = config.get("pipeline", {}).get("cooldown_ms", 1600)
        self.max_recording_seconds = config.get("recording", {}).get("max_seconds", 8.0)

        self.start_listening(ww_engine_name, config, device_index)
        self.pipeline_active = True
        self.pipeline_stage = "LISTENING"
        self._broadcast_pipeline_status("LISTENING", "Waiting for wake word KIWI...")
        self.log("PIPELINE", f"Full Voice Pipeline started. Wake word: KIWI -> Whistle STT -> {self.selected_tts} TTS.")

    def stop_pipeline(self):
        self.pipeline_active = False
        self.pipeline_stage = "IDLE"
        self.stop_listening()
        self._broadcast_pipeline_status("IDLE", "Pipeline stopped.")
        self.log("PIPELINE", "Full Voice Pipeline stopped.")

    def emergency_stop(self):
        self.stop_stream()
        sd.stop()
        self._broadcast_pipeline_status("IDLE", "Emergency stop triggered.")
        self.log("SYSTEM", "Emergency stop executed. All audio streams and operations stopped.")

    def start_manual_recording(self, device_index: Optional[int] = None):
        if device_index is not None and self.selected_device != device_index:
            self.change_device(device_index)
        elif not self.is_running:
            self.start_stream(device_index)
        with self.lock:
            self.recorded_chunks = []
            self.recording_start_time = time.time()
            self.is_manual_recording = True
        dev_info = f"device index {self.selected_device}" if self.selected_device is not None else "default microphone"
        self.log("REC", f"Manual recording started from {dev_info}.")
        manager.broadcast_sync({"type": "recording_status", "status": "recording", "source": "manual"})

    def stop_manual_recording(self) -> Dict[str, Any]:
        with self.lock:
            self.is_manual_recording = False
            chunks = list(self.recorded_chunks)
            self.recorded_chunks = []

        if not chunks:
            self.log("REC", "Manual recording stopped, but no audio was captured.")
            return {"error": "No audio captured"}

        raw_pcm = np.concatenate(chunks, axis=0)
        filename = f"manual_{int(time.time())}.wav"
        filepath = ROOT / "recordings" / filename
        filepath.parent.mkdir(parents=True, exist_ok=True)
        sf.write(str(filepath), raw_pcm, self.sample_rate)

        info = sf.info(str(filepath))
        peak_amp = int(np.max(np.abs(raw_pcm))) if len(raw_pcm) > 0 else 0
        if peak_amp < 150:
            self.log("WARN", f"Recording '{filename}' is nearly silent (peak amplitude: {peak_amp}/32767). If not hearing your voice, switch to 'Microphone Array' in the top dropdown.")

        rec_id = add_recording(
            filename=filename,
            filepath=str(filepath),
            duration_s=info.duration,
            sample_rate=info.samplerate,
            file_size_bytes=filepath.stat().st_size,
            source="manual"
        )
        self.log("REC", f"Manual recording saved: {filename} ({info.duration:.2f}s, {filepath.stat().st_size} bytes, peak: {peak_amp})")
        res = {
            "id": rec_id,
            "filename": filename,
            "filepath": f"/recordings/{filename}",
            "duration": round(info.duration, 2),
            "sample_rate": info.samplerate,
            "size": filepath.stat().st_size,
            "peak": peak_amp,
            "is_silent": peak_amp < 150
        }
        self.last_recording_info = res
        manager.broadcast_sync({"type": "recording_status", "status": "saved", "recording": res})
        return res

    def _audio_callback(self, indata, frames, time_info, status):
        # 0. Multi-channel to mono mixdown
        if indata.shape[1] > 1:
            raw_pcm = np.mean(indata, axis=1).astype(np.int16)
        else:
            raw_pcm = indata[:, 0].copy()

        # Resample to 16000 Hz if hardware opened at a different native rate (e.g. 44.1k or 48k)
        if self.hardware_sample_rate != 16000:
            target_len = int(len(raw_pcm) * (16000.0 / self.hardware_sample_rate))
            if target_len > 0:
                pcm16 = scipy_signal.resample(raw_pcm.astype(np.float32), target_len).astype(np.int16)
            else:
                pcm16 = raw_pcm
        else:
            pcm16 = raw_pcm
        
        # If speaker playback or cooldown is active, discard mic input to prevent acoustic echo and feedback
        if self.is_speaker_playing:
            return

        # 1. Pre-roll ring buffer
        self.pre_roll_buffer.append(pcm16)
        if len(self.pre_roll_buffer) > self.pre_roll_max_chunks:
            self.pre_roll_buffer.pop(0)

        # 2. Silero VAD evaluation
        speech_prob = 0.0
        now = time.time()
        if self.vad_model is not None and self.vad_enabled:
            try:
                # Convert chunk to float32 normalized in [-1, 1]
                chunk_float = torch.from_numpy(pcm16.astype(np.float32) / 32768.0)
                speech_prob = float(self.vad_model(chunk_float, self.sample_rate))
                
                was_speaking = self.is_speaking
                if speech_prob >= self.speech_prob_threshold:
                    if not self.is_speaking:
                        self.speech_start_time = now
                    self.is_speaking = True
                    self.last_speech_time = now
                else:
                    if self.is_speaking and (now - self.last_speech_time) > (self.silence_ms / 1000.0):
                        self.is_speaking = False

                manager.broadcast_sync({
                    "type": "vad",
                    "speech_prob": round(speech_prob, 3),
                    "is_speaking": self.is_speaking
                })
            except Exception:
                pass

        # 3. Handle manual recording accumulation
        if self.is_manual_recording:
            self.recorded_chunks.append(pcm16)
            if (now - self.recording_start_time) >= self.max_recording_seconds:
                threading.Thread(target=self.stop_manual_recording, daemon=True).start()
            return

        # 4. Handle pipeline speech recording after wake word detection
        if self.is_pipeline_recording:
            self.recorded_chunks.append(pcm16)
            duration = now - self.recording_start_time

            if speech_prob >= self.speech_prob_threshold:
                self.pipeline_speech_detected = True

            # If user has spoken and then paused for silence_ms, terminate recording immediately
            if self.pipeline_speech_detected:
                silence_elapsed = now - self.last_speech_time
                if duration >= 0.6 and silence_elapsed >= (self.silence_ms / 1000.0):
                    self.is_pipeline_recording = False
                    threading.Thread(target=self._finish_pipeline_recording, daemon=True).start()
                    return
            else:
                # If user said KIWI but hasn't spoken within 3.0 seconds, timeout gracefully
                if duration >= 3.0:
                    self.is_pipeline_recording = False
                    threading.Thread(target=self._finish_pipeline_recording, daemon=True).start()
                    return

            if duration >= self.max_recording_seconds:
                self.is_pipeline_recording = False
                threading.Thread(target=self._finish_pipeline_recording, daemon=True).start()
                return
            return

        # 5. Wake word detection (only if listening and not in active recording or playback)
        if self.is_listening and not self.pause_wake_detection and not self.is_pipeline_recording and not self.is_speaker_playing and self.pipeline_stage == "LISTENING":
            # Check cooldown debounce
            if now < self.wake_cooldown_until:
                return

            self.wake_accumulator.append(pcm16)
            total_samples = sum(len(c) for c in self.wake_accumulator)

            # openWakeWord expects 1280 samples (80ms at 16kHz)
            if total_samples >= 1280:
                frame_data = np.concatenate(self.wake_accumulator, axis=0)
                eval_frame = frame_data[:1280]
                remainder = frame_data[1280:]
                self.wake_accumulator = [remainder] if len(remainder) > 0 else []

                engine = self.openwakeword_engine if self.active_wakeword_engine_name == "openwakeword" else self.porcupine_engine
                if engine is not None and engine.is_ready():
                    try:
                        result = engine.process_frame(eval_frame)
                        score = result.get("score", 0.0)
                        latency = result.get("latency_ms", 0.0)

                        # Dual verification: Wake word score + VAD speech gate
                        # High background noise (clicks, bangs, static, fan hum) has low speech_prob (< 0.35)
                        speech_present = (not self.vad_enabled) or self.is_speaking or (speech_prob >= 0.35) or ((now - self.last_speech_time) < 1.0)

                        is_hit = (score >= self.wake_threshold) and speech_present
                        if is_hit:
                            self.wake_consecutive_hits += 1
                        else:
                            self.wake_consecutive_hits = max(0, self.wake_consecutive_hits - 1)

                        # Require at least 2 consecutive positive evaluations (patience debounce)
                        detected = is_hit and (self.wake_consecutive_hits >= 2)

                        manager.broadcast_sync({
                            "type": "wake_score",
                            "score": round(score, 3),
                            "detected": detected,
                            "latency_ms": latency
                        })

                        if detected:
                            self.wake_consecutive_hits = 0
                            self.wake_cooldown_until = now + 1.8  # 1.8s debounce cooldown
                            self.detection_count += 1
                            self.last_detection_timestamp = time.strftime("%H:%M:%S")
                            self.last_score = score
                            self.log("WAKE", f"KIWI DETECTED! (score: {score:.3f}, latency: {latency:.1f}ms)")
                            
                            add_detection(
                                engine=self.active_wakeword_engine_name,
                                model_name="kiwi",
                                score=score,
                                threshold=self.wake_threshold,
                                latency_ms=latency
                            )
                            manager.broadcast_sync({
                                "type": "wake_detected",
                                "count": self.detection_count,
                                "timestamp": self.last_detection_timestamp,
                                "score": round(score, 3),
                                "latency_ms": latency
                            })

                            if self.pipeline_active:
                                self._trigger_pipeline_speech_recording()
                    except Exception as e:
                        pass

    def _trigger_pipeline_speech_recording(self):
        with self.lock:
            # Immediate mutual exclusion: prevent re-triggering while already recording or speaking
            if self.is_pipeline_recording or self.is_speaker_playing:
                return
            self.pause_wake_detection = True
            self.is_pipeline_recording = True
            self.pipeline_speech_detected = False
            self.pipeline_stage = "RECORDING"
            # Include pre-roll buffer so initial syllable isn't clipped
            self.recorded_chunks = list(self.pre_roll_buffer)
            self.recording_start_time = time.time()
            self.last_speech_time = time.time()

        self._broadcast_pipeline_status("RECORDING", "Wake word detected. Recording user speech...")
        self.log("REC", "Recording user command started (VAD silence monitoring active).")

    def _finish_pipeline_recording(self):
        self.pipeline_stage = "TRANSCRIBING"
        self._broadcast_pipeline_status("TRANSCRIBING", "Speech segment completed. Transcribing with Whistle STT...")
        
        with self.lock:
            chunks = list(self.recorded_chunks)
            self.recorded_chunks = []

        if not chunks:
            self.log("REC", "No audio collected during pipeline recording.")
            self._resume_pipeline_listening()
            return

        raw_pcm = np.concatenate(chunks, axis=0)
        filename = f"pipeline_{int(time.time())}.wav"
        filepath = ROOT / "recordings" / filename
        filepath.parent.mkdir(parents=True, exist_ok=True)
        sf.write(str(filepath), raw_pcm, self.sample_rate)

        info = sf.info(str(filepath))
        rec_id = add_recording(
            filename=filename,
            filepath=str(filepath),
            duration_s=info.duration,
            sample_rate=info.samplerate,
            file_size_bytes=filepath.stat().st_size,
            source="pipeline"
        )
        self.log("REC", f"User speech saved: {filename} ({info.duration:.2f}s)")
        manager.broadcast_sync({
            "type": "recording_status",
            "status": "saved",
            "recording": {
                "id": rec_id,
                "filename": filename,
                "filepath": f"/recordings/{filename}",
                "duration": round(info.duration, 2),
                "size": filepath.stat().st_size
            }
        })

        # Run STT via Whistle
        t_stt_start = time.perf_counter()
        try:
            self.log("STT", "Cactus Whistle transcription started...")
            stt = self.get_stt()
            transcription = stt.transcribe(filepath)
            stt_latency = time.perf_counter() - t_stt_start
            text = transcription.get("text", "").strip()
            self.log("STT", f"Transcription completed in {stt_latency:.2f}s: \"{text}\"")
            
            add_transcription(
                audio_path=str(filepath),
                text=text,
                duration_s=info.duration,
                sample_rate=info.samplerate,
                process_time_s=stt_latency,
                engine="whistle"
            )
            manager.broadcast_sync({
                "type": "stt_result",
                "text": text,
                "latency_s": round(stt_latency, 3),
                "audio_file": f"/recordings/{filename}"
            })
        except Exception as e:
            self.log("ERROR", f"Whistle STT failed: {e}")
            self._resume_pipeline_listening()
            return

        if not text:
            self.log("PIPELINE", "No recognizable speech detected. Returning to listening.")
            self._resume_pipeline_listening()
            return

        # Determine response text (Sprout Offline Dialog Assistant vs Echo mode)
        from backend.runtime import state
        from backend.dialog_manager import dialog_manager
        pipe_mode = state.config.get("pipeline", {}).get("mode", "assistant")
        reply_text = dialog_manager.generate_response(text, mode=pipe_mode)

        # Run TTS
        self.pipeline_stage = "SYNTHESIZING"
        self._broadcast_pipeline_status("SYNTHESIZING", f"Synthesizing speech with {self.selected_tts} TTS...")
        t_tts_start = time.perf_counter()
        out_wav = ROOT / "outputs" / f"reply_{int(time.time())}.wav"
        try:
            tts_cfg = state.config.get("tts", {})
            kid_mode = tts_cfg.get("kid_voice", True)
            speed = float(tts_cfg.get("speed", 0.80))
            pitch = float(tts_cfg.get("pitch", 4.0))
            volume = float(tts_cfg.get("volume", 1.0))
            voice = tts_cfg.get("voice", "")

            tts = self.get_tts(self.selected_tts, state.config)
            kid_label = " (Kid Voice Persona)" if kid_mode else ""
            self.log("TTS", f"{self.selected_tts.upper()}{kid_label} generating audio for: \"{reply_text}\"")
            tts_res = tts.generate(
                text=reply_text,
                out_path=out_wav,
                voice=voice,
                speed=speed,
                pitch=pitch,
                volume=volume,
                kid_mode=kid_mode
            )
            tts_latency = time.perf_counter() - t_tts_start
            self.log("TTS", f"Synthesis complete in {tts_latency:.2f}s (Audio: {tts_res.get('audio_duration', 0.0):.2f}s, RTF: {tts_res.get('rtf', 0.0):.3f})")
            
            manager.broadcast_sync({
                "type": "tts_result",
                "audio_url": f"/outputs/{out_wav.name}",
                "text": reply_text,
                "user_text": text,
                "latency_s": round(tts_latency, 3),
                "audio_duration": tts_res.get("audio_duration", 0.0),
                "rtf": tts_res.get("rtf", 0.0)
            })
        except Exception as e:
            self.log("ERROR", f"TTS synthesis failed: {e}")
            self._resume_pipeline_listening()
            return

        # Run Speaker Playback with ANTI-SELF-TRIGGER PAUSE & ACOUSTIC SUPPRESSION
        self.pipeline_stage = "PLAYING"
        self._broadcast_pipeline_status("PLAYING", f"Sprout speaking: \"{reply_text}\" (Mic muted)...")
        self.log("PIPELINE", "Audio playback started. Mic input discarded during playback to eliminate acoustic echo.")
        
        # Explicitly mute mic input and pause wake word detection during playback & cooldown
        self.pause_wake_detection = True
        self.is_speaker_playing = True
        try:
            audio_data, sr = sf.read(str(out_wav))
            sd.play(audio_data, sr)
            sd.wait()
            self.log("PIPELINE", "Playback finished.")
        except Exception as e:
            self.log("ERROR", f"Playback failed: {e}")

        # Cooldown phase
        self.pipeline_stage = "COOLDOWN"
        self._broadcast_pipeline_status("COOLDOWN", f"Echo cooldown ({self.cooldown_ms}ms)...")
        time.sleep(self.cooldown_ms / 1000.0)

        self.is_speaker_playing = False

        # Clear any accumulated microphone audio during playback/cooldown
        with self.lock:
            self.wake_accumulator.clear()
            self.wake_consecutive_hits = 0
            self.pre_roll_buffer.clear()
            self.is_speaking = False
            self.last_speech_time = 0.0

        # Resume listening
        self._resume_pipeline_listening()

    def _resume_pipeline_listening(self):
        self.is_speaker_playing = False
        self.is_pipeline_recording = False
        if self.pipeline_active:
            self.pause_wake_detection = False
            self.pipeline_stage = "LISTENING"
            self._broadcast_pipeline_status("LISTENING", "Listening for KIWI...")
            self.log("PIPELINE", "Resumed wake-word listening.")
        else:
            self.pause_wake_detection = False
            self.pipeline_stage = "IDLE"
            self._broadcast_pipeline_status("IDLE", "Pipeline idle.")

    def _broadcast_pipeline_status(self, stage: str, message: str):
        manager.broadcast_sync({
            "type": "pipeline_status",
            "stage": stage,
            "message": message
        })

    @staticmethod
    def get_waveform_peaks(filepath: Path, num_peaks: int = 100) -> List[float]:
        try:
            if not filepath.exists():
                return []
            data, sr = sf.read(str(filepath), dtype="float32")
            if len(data.shape) > 1:
                data = data[:, 0]
            if len(data) == 0:
                return []
            chunk_len = max(1, len(data) // num_peaks)
            peaks = []
            for i in range(num_peaks):
                segment = data[i * chunk_len : (i + 1) * chunk_len]
                if len(segment) > 0:
                    peak = float(np.max(np.abs(segment)))
                    peaks.append(round(min(1.0, peak), 3))
                else:
                    peaks.append(0.0)
            return peaks
        except Exception:
            return []

audio_manager = AudioManager()
