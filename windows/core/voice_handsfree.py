"""
Adeet AI — Phase 7 Local Hands-Free Audio, Silero VAD, Streaming Whisper & Wake-Word Engine.

Invariants:
- Zero audio files written to disk; zero audio uploaded to cloud models.
- Silero VAD (faster_whisper.vad.SileroVADModel) endpoints speech with configurable silence delay (500-2000ms).
- Real-time Windows WASAPI speaker peak monitoring (pycaw IAudioMeterInformation) + VoiceEngine TTS gating
  prevent YouTube/calls/AI speech from triggering actions while still permitting barge-in 'stop'.
- Wake word 'Hey Adeet' keeps zero transcript/action activity until triggered locally.
"""

import math
import queue
import re
import threading
import time
from typing import Any, Callable, Dict, List, Optional

import numpy as np


WAKE_WORD_RE = re.compile(r"\b(?:hey\s+adeet|ok\s+adeet|adeet)\b", re.IGNORECASE)
_VIRTUAL_OR_MAPPER_RE = re.compile(
    r"(voicemod|virtual|vb-audio|cable\s+output|stereo\s+mix|loopback|what\s+u\s+hear|sound\s+mapper|primary\s+sound\s+capture)",
    re.IGNORECASE,
)
_PREFERRED_HW_MIC_RE = re.compile(
    r"(array|usb|headset|buds|airpods|webcam|blue|yeti|shure|rode|hyperx)",
    re.IGNORECASE,
)
SAMPLE_RATE = 16000
FRAME_SAMPLES = 512  # 32ms @ 16kHz — exact SileroVADModel window size


class SystemSpeakerMonitor:
    """Queries Windows WASAPI loopback render peak via pycaw to exclude PC speaker playback."""

    def __init__(self) -> None:
        self._meter = None
        self._init_attempted = False
        self._lock = threading.Lock()

    def _ensure_meter(self) -> None:
        if self._init_attempted:
            return
        with self._lock:
            if self._init_attempted:
                return
            self._init_attempted = True
            try:
                import comtypes
                from comtypes import CLSCTX_ALL
                from pycaw.pycaw import AudioUtilities, IAudioMeterInformation

                try:
                    comtypes.CoInitialize()
                except Exception:
                    pass
                devs = AudioUtilities.GetSpeakers()
                ep = getattr(devs, "_dev", devs)
                iface = ep.Activate(IAudioMeterInformation._iid_, CLSCTX_ALL, None)
                self._meter = iface.QueryInterface(IAudioMeterInformation)
            except Exception:
                self._meter = None

    def get_peak(self) -> float:
        self._ensure_meter()
        if self._meter is None:
            return 0.0
        try:
            return float(max(0.0, min(1.0, self._meter.GetPeakValue())))
        except Exception:
            return 0.0


class HandsFreeVoiceService:
    """Manages continuous RAM-only PortAudio capture, Silero VAD, streaming Whisper, and wake word."""

    def __init__(self, voice_engine: Any = None, on_event: Optional[Callable[[Dict[str, Any]], None]] = None) -> None:
        self.voice_engine = voice_engine
        self.on_event = on_event
        self.speaker_monitor = SystemSpeakerMonitor()

        self._lock = threading.RLock()
        self._running = False
        self._wake_standby = False
        self._stop_evt = threading.Event()
        self._worker: Optional[threading.Thread] = None
        self._vad_model = None
        self._vad_loaded = False

        self._events_lock = threading.Lock()
        self._events: List[Dict[str, Any]] = []
        self._seq = 0

        # Active listening configuration
        self.listening_mode = "tap"  # tap | hold | wake | follow-up
        self.silence_delay_ms = 900
        self.language = "auto"
        self.microphone = ""
        self.wake_word = False

    def _emit(self, channel: str, payload: Dict[str, Any]) -> None:
        with self._events_lock:
            self._seq += 1
            evt = {"id": self._seq, "channel": channel, "payload": payload, "ts": time.time()}
            self._events.append(evt)
            if len(self._events) > 240:
                self._events = self._events[-240:]
        if callable(self.on_event):
            try:
                self.on_event(evt)
            except Exception:
                pass

    def get_events_since(self, since_id: int = 0) -> List[Dict[str, Any]]:
        s = int(since_id or 0)
        with self._events_lock:
            return [e for e in self._events if int(e["id"]) > s]

    def _ensure_vad(self):
        if self._vad_loaded:
            return self._vad_model
        self._vad_loaded = True
        try:
            from faster_whisper import vad
            self._vad_model = vad.get_vad_model()
        except Exception as exc:
            print(f"[HandsFreeVoice VAD Warning]: {exc}")
            self._vad_model = None
        return self._vad_model

    def _ensure_whisper(self):
        if self.voice_engine is not None and hasattr(self.voice_engine, "_ensure_whisper"):
            self.voice_engine._ensure_whisper()
            return getattr(self.voice_engine, "whisper_model", None)
        return None

    def _warm_vad_and_whisper_async(self) -> None:
        if not self._vad_loaded:
            threading.Thread(target=self._ensure_vad, daemon=True, name="AdeetVadWarmup").start()
        if self.voice_engine is not None and not getattr(self.voice_engine, "whisper_loaded", False):
            threading.Thread(target=self._ensure_whisper, daemon=True, name="AdeetWhisperWarmup").start()

    def list_input_microphones(self) -> List[Dict[str, Any]]:
        hw_pref: List[Dict[str, Any]] = []
        hw: List[Dict[str, Any]] = []
        virt: List[Dict[str, Any]] = []
        seen = set()
        try:
            import sounddevice as sd
            devs = sd.query_devices()
            for idx, d in enumerate(devs):
                if int(d.get("max_input_channels") or 0) <= 0:
                    continue
                if int(d.get("hostapi") or 0) != 0:
                    continue
                name = str(d.get("name") or f"Mic {idx}").strip()
                key = name.lower()
                if key in seen or "sound mapper" in key:
                    continue
                seen.add(key)
                rec = {"index": int(idx), "name": name}
                if _VIRTUAL_OR_MAPPER_RE.search(name):
                    virt.append(rec)
                elif _PREFERRED_HW_MIC_RE.search(name):
                    hw_pref.append(rec)
                else:
                    hw.append(rec)
        except Exception:
            if self.voice_engine is not None and hasattr(self.voice_engine, "list_audio_devices"):
                for d in (self.voice_engine.list_audio_devices().get("inputs") or []):
                    nm = str(d.get("name") or "").strip()
                    if nm and nm.lower() not in seen:
                        seen.add(nm.lower())
                        rec = {"index": int(d.get("index", 0)), "name": nm}
                        if _VIRTUAL_OR_MAPPER_RE.search(nm):
                            virt.append(rec)
                        elif _PREFERRED_HW_MIC_RE.search(nm):
                            hw_pref.append(rec)
                        else:
                            hw.append(rec)
        return hw_pref + hw + virt

    def _resolve_sd_device(self) -> Optional[int]:
        try:
            import sounddevice as sd
            devs = sd.query_devices()
            target = str(self.microphone or "").strip().lower()
            if target:
                for idx, d in enumerate(devs):
                    if int(d.get("max_input_channels") or 0) > 0 and target in str(d.get("name") or "").lower():
                        return int(idx)
            # Default: prefer genuine non-virtual hardware array/USB/headset MME microphones over unplugged analog jacks or Voicemod
            mme_non_virtual = []
            for idx, d in enumerate(devs):
                if int(d.get("max_input_channels") or 0) <= 0 or int(d.get("hostapi") or 0) != 0:
                    continue
                name = str(d.get("name") or "")
                if not _VIRTUAL_OR_MAPPER_RE.search(name):
                    mme_non_virtual.append((0 if _PREFERRED_HW_MIC_RE.search(name) else 1, int(idx)))
            if mme_non_virtual:
                mme_non_virtual.sort(key=lambda item: (item[0], item[1]))
                return mme_non_virtual[0][1]
            for idx, d in enumerate(devs):
                if int(d.get("max_input_channels") or 0) > 0:
                    name = str(d.get("name") or "")
                    if not _VIRTUAL_OR_MAPPER_RE.search(name):
                        return int(idx)
        except Exception:
            pass
        return None

    def get_status(self) -> Dict[str, Any]:
        return {
            "running": bool(self._running),
            "wake_standby": bool(self._wake_standby),
            "listening_mode": self.listening_mode,
            "silence_delay_ms": self.silence_delay_ms,
            "language": self.language,
            "microphone": self.microphone,
            "wake_word": bool(self.wake_word),
            "microphones": self.list_input_microphones(),
        }

    def start(
        self,
        listening_mode: str = "tap",
        silence_delay_ms: int = 900,
        language: str = "auto",
        microphone: str = "",
        wake_word: bool = False,
    ) -> Dict[str, Any]:
        with self._lock:
            self.stop_sync(reason="restart", emit_idle=False)
            self.listening_mode = str(listening_mode or "tap").strip().lower()
            self.silence_delay_ms = max(500, min(2000, int(silence_delay_ms or 900)))
            self.language = str(language or "auto").strip().lower()
            self.microphone = str(microphone or "").strip()
            self.wake_word = bool(wake_word or self.listening_mode == "wake")
            self._wake_standby = bool(self.listening_mode == "wake")
            self._stop_evt.clear()
            self._running = True

            self._worker = threading.Thread(target=self._run_loop, daemon=True, name="AdeetHandsFreeVoice")
            self._worker.start()

        return {"status": "started", "micOpen": not self._wake_standby, "wakeActive": self.wake_word}

    def stop_sync(self, reason: str = "stopped", emit_idle: bool = True) -> Dict[str, Any]:
        with self._lock:
            self._stop_evt.set()
            w = self._worker
            self._worker = None
            was_running = self._running
            self._running = False
            self._wake_standby = False
        if w is not None and w.is_alive() and threading.current_thread() is not w:
            w.join(timeout=0.5)
        if was_running and emit_idle:
            self._emit("voice:state", {"state": "idle", "micOpen": False, "reason": reason})
        return {"status": "stopped", "micOpen": False, "reason": reason}

    def _speech_prob(self, frame_f32: np.ndarray, vad_model: Any) -> float:
        rms = float(np.sqrt(np.mean(np.square(frame_f32))))
        if vad_model is not None:
            try:
                out = vad_model(frame_f32)
                prob = float(np.asarray(out).reshape(-1)[0])
                return prob
            except Exception:
                pass
        return min(1.0, rms * 14.0)

    def _transcribe_ram_audio(self, audio_f32: np.ndarray, model: Any) -> Dict[str, Any]:
        if model is None or audio_f32.size < int(SAMPLE_RATE * 0.25):
            return {"text": "", "confidence": 0.0}
        lang = None
        if self.language in ("en", "english"):
            lang = "en"
        elif self.language in ("hi", "hindi"):
            lang = "hi"
        try:
            lock = getattr(self.voice_engine, "_whisper_lock", None)
            if lock is not None:
                lock.acquire()
            try:
                segs, _info = model.transcribe(
                    audio_f32,
                    language=lang,
                    beam_size=1,
                    best_of=1,
                    temperature=0.0,
                    vad_filter=False,
                    without_timestamps=True,
                )
                seg_list = list(segs)
            finally:
                if lock is not None:
                    lock.release()
            texts = [str(s.text or "").strip() for s in seg_list if str(s.text or "").strip()]
            text = " ".join(texts).strip()
            if not text:
                return {"text": "", "confidence": 0.0}
            confs = []
            for s in seg_list:
                alp = float(getattr(s, "avg_logprob", -0.35))
                nsp = float(getattr(s, "no_speech_prob", 0.1))
                p = math.exp(max(-4.0, min(0.0, alp))) * max(0.0, 1.0 - nsp)
                confs.append(p)
            conf = round(sum(confs) / max(1, len(confs)), 3)
            return {"text": text, "confidence": conf}
        except Exception as exc:
            print(f"[HandsFreeVoice Transcribe Error]: {exc}")
            return {"text": "", "confidence": 0.0}

    def _run_loop(self) -> None:
        try:
            import sounddevice as sd
        except Exception as exc:
            self._emit("voice:state", {"state": "idle", "micOpen": False, "error": f"Audio input library unavailable: {exc}"})
            self._running = False
            return

        dev_idx = self._resolve_sd_device()
        audio_q: "queue.Queue[np.ndarray]" = queue.Queue(maxsize=96)

        def _cb(indata, frames, _time_info, status):
            if self._stop_evt.is_set():
                return
            try:
                audio_q.put_nowait(np.array(indata[:, 0], dtype=np.float32, copy=True))
            except queue.Full:
                pass

        try:
            stream = sd.InputStream(
                samplerate=SAMPLE_RATE,
                channels=1,
                dtype="float32",
                blocksize=FRAME_SAMPLES,
                device=dev_idx,
                callback=_cb,
            )
            stream.start()
        except Exception as exc:
            self._emit("voice:state", {"state": "idle", "micOpen": False, "error": f"Microphone unavailable: {exc}. Type below instead."})
            self._running = False
            return

        self._warm_vad_and_whisper_async()
        vad_model = self._vad_model
        whisper_model = None

        speech_frames: List[np.ndarray] = []
        wake_ring: List[np.ndarray] = []
        speech_active = False
        last_speech_ts = time.monotonic()
        last_partial_ts = 0.0
        last_level_ts = 0.0
        last_wake_check_ts = 0.0
        tts_muted_utterance = False
        speaker_muted_utterance = False
        silence_limit_sec = self.silence_delay_ms / 1000.0
        max_utterance_sec = 18.0
        wake_mode = self._wake_standby

        try:
            while not self._stop_evt.is_set():
                try:
                    frame = audio_q.get(timeout=0.1)
                except queue.Empty:
                    if speech_active and (time.monotonic() - last_speech_ts) >= silence_limit_sec:
                        # Finalize accumulated speech on silence timeout
                        pass
                    else:
                        continue
                else:
                    rms = float(np.sqrt(np.mean(np.square(frame))))
                    norm_level = round(min(1.0, rms * 28.0), 3)
                    now = time.monotonic()
                    if (now - last_level_ts) >= 0.06 and not wake_mode:
                        last_level_ts = now
                        self._emit("voice:level", {"level": norm_level})

                    tts_now = bool(self.voice_engine and getattr(self.voice_engine, "_is_speaking_now", False))
                    spk_peak = self.speaker_monitor.get_peak()
                    # Speaker loopback exclusion: ignore external audio bleed unless user voice clearly exceeds speaker floor
                    external_audio_dominant = (not tts_now) and (spk_peak >= 0.035) and (rms < (0.045 + spk_peak * 0.25))

                    vad_model = vad_model or self._vad_model
                    prob = self._speech_prob(frame, vad_model)
                    is_speech = (prob >= 0.42 or rms >= 0.015)

                    if wake_mode:
                        wake_ring.append(frame)
                        if len(wake_ring) > 64:  # ~2.05s RAM ring
                            wake_ring = wake_ring[-64:]
                        if is_speech and not external_audio_dominant and not tts_now and (now - last_wake_check_ts) >= 0.65 and len(wake_ring) >= 16:
                            last_wake_check_ts = now
                            whisper_model = whisper_model or self._ensure_whisper()
                            buf = np.concatenate(wake_ring)
                            res = self._transcribe_ram_audio(buf, whisper_model)
                            if WAKE_WORD_RE.search(res.get("text") or ""):
                                wake_mode = False
                                self._wake_standby = False
                                wake_ring.clear()
                                speech_frames.clear()
                                self._emit("voice:state", {"state": "listening", "micOpen": True, "wakeTriggered": True})
                        continue

                    if is_speech:
                        if not speech_active:
                            speech_active = True
                            speech_frames = []
                            tts_muted_utterance = tts_now
                            speaker_muted_utterance = external_audio_dominant
                            if not external_audio_dominant and not tts_now:
                                self._emit("voice:state", {"speech_detected": True})
                        else:
                            if tts_now:
                                tts_muted_utterance = True
                            if external_audio_dominant:
                                speaker_muted_utterance = True
                        speech_frames.append(frame)
                        last_speech_ts = now

                        if (now - last_partial_ts) >= 0.55 and len(speech_frames) >= 15 and not tts_muted_utterance and not speaker_muted_utterance:
                            last_partial_ts = now
                            whisper_model = whisper_model or self._ensure_whisper()
                            p_audio = np.concatenate(speech_frames)
                            p_res = self._transcribe_ram_audio(p_audio, whisper_model)
                            if p_res.get("text"):
                                self._emit("voice:transcript", {
                                    "text": p_res["text"],
                                    "partial": True,
                                    "final": False,
                                    "confidence": p_res["confidence"],
                                    "speaker_active": False,
                                    "tts_speaking": False,
                                })
                        if (len(speech_frames) * FRAME_SAMPLES / SAMPLE_RATE) < max_utterance_sec:
                            continue
                    elif speech_active:
                        speech_frames.append(frame)
                        if (time.monotonic() - last_speech_ts) < silence_limit_sec:
                            continue

                if speech_active and speech_frames:
                    full_audio = np.concatenate(speech_frames)
                    speech_frames = []
                    speech_active = False
                    whisper_model = whisper_model or self._ensure_whisper()
                    res = self._transcribe_ram_audio(full_audio, whisper_model)
                    if res.get("text"):
                        self._emit("voice:transcript", {
                            "text": res["text"],
                            "partial": False,
                            "final": True,
                            "confidence": res["confidence"],
                            "speaker_active": speaker_muted_utterance,
                            "tts_speaking": tts_muted_utterance,
                        })
                    tts_muted_utterance = False
                    speaker_muted_utterance = False
                    if self.listening_mode in ("tap", "hold"):
                        break
                    if self.wake_word and self.listening_mode == "wake":
                        wake_mode = True
                        self._wake_standby = True
        finally:
            try:
                stream.stop()
                stream.close()
            except Exception:
                pass
            with self._lock:
                self._running = False
                self._wake_standby = False
