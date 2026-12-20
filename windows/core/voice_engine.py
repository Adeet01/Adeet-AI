"""
Voice Engine V7 — Fast Streaming Neural TTS + Offline SAPI WAV + Stoppable Mic & Transcribe
Mic: Event-driven Windows winmm.dll MCI recorder + WAV upload + Faster-Whisper / Google STT.
Playback: Chunked streaming Edge Neural TTS (with SAPI WAV offline fallback) + native MCI.
"""

import array
import asyncio
import ctypes
import html as _html_stdlib
import importlib.util
import io
import json
import math
import os
import queue
import re
import tempfile
import threading
import time
import wave
from collections import OrderedDict
import requests

WHISPER_AVAILABLE = importlib.util.find_spec("faster_whisper") is not None


class VoiceEngine:
    def __init__(self, config_path=None):
        self.enabled = True
        self._tts_queue = queue.Queue(maxsize=16)
        self._tts_lock = threading.Lock()
        self._tts_started = False
        self._play_generation = 0
        self._whisper_lock = threading.Lock()
        self._listen_lock = threading.Lock()
        self._listen_stop_event = threading.Event()
        self._listen_cancelled = False
        self._listen_session_id = 0
        self._is_listening = False
        self._listen_result = {"status": "idle", "text": ""}

        # Load voice config without shipping hardcoded secrets
        self.voice_type = "neural_free"
        self.neural_voice = "hi-IN-MadhurNeural"
        self.speech_rate = 1.0
        self.speech_volume = 1.0
        self.echo_protection = True
        self._is_speaking_now = False
        self.elevenlabs_key = os.environ.get("ELEVENLABS_API_KEY", "").strip()
        self.elevenlabs_voice_id = "JBFqnCBsd6RMkjVDRZzb"
        
        if config_path is None:
            try:
                from core.paths import get_config_path
                config_path = get_config_path()
            except Exception:
                base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
                config_path = os.path.join(base_dir, "config.json")
            
        if os.path.exists(config_path):
            try:
                with open(config_path, "r", encoding="utf-8") as f:
                    cfg = json.load(f)
                    self.voice_type = cfg.get("voice_type", "neural_free")
                    self.neural_voice = cfg.get("neural_voice", "en-US-ChristopherNeural")
                    try:
                        self.speech_rate = max(0.5, min(2.0, float(cfg.get("speech_rate", 1.0))))
                    except Exception:
                        self.speech_rate = 1.0
                    try:
                        self.speech_volume = max(0.1, min(1.0, float(cfg.get("speech_volume", 1.0))))
                    except Exception:
                        self.speech_volume = 1.0
                    k = str(cfg.get("api_keys", {}).get("elevenlabs") or "").strip()
                    if k and not ("..." in k and len(k) <= 24):
                        self.elevenlabs_key = k
                    vid = cfg.get("elevenlabs_voice_id")
                    if vid:
                        self.elevenlabs_voice_id = vid
            except Exception as e:
                print(f"[VoiceEngine Config Warning]: {e}")

        self.whisper_model = None
        self.whisper_loaded = False
        self.preferred_input_device = None
        self._edge_loop = None
        self._edge_loop_thread = None
        self._edge_loop_lock = threading.Lock()
        self._edge_connector = None
        self._edge_cooldown_until = 0.0
        self._edge_last_err = ""
        self._audio_cache: "OrderedDict[tuple, dict]" = OrderedDict()
        self._audio_cache_lock = threading.Lock()
        self._audio_cache_max = 48
        self.warmup_async()

    def warmup_async(self):
        """Pre-starts the persistent Edge-TTS event loop cleanly without blocking app boot."""
        try:
            threading.Thread(target=self._ensure_edge_loop, daemon=True, name="AdeetEdgeTTSWarmup").start()
        except Exception:
            pass

    def _ensure_whisper(self):
        """Lazily loads local faster-whisper model only when voice transcription is requested."""
        if self.whisper_loaded or not WHISPER_AVAILABLE:
            return
        with self._whisper_lock:
            if self.whisper_loaded:
                return
            try:
                from faster_whisper import WhisperModel
                self.whisper_model = WhisperModel("tiny", device="cpu", compute_type="int8")
                self.whisper_loaded = True
                print("[Adeet AI Voice]: Local Faster-Whisper neural STT online (Uncensored Local Pipeline).")
            except Exception as e:
                print(f"[VoiceEngine Whisper Load Warning]: {e}")

    def _ensure_tts_worker(self):
        """Starts the TTS worker thread lazily on first speech request."""
        if self._tts_started:
            return
        with self._tts_lock:
            if self._tts_started:
                return
            self._tts_started = True
            t = threading.Thread(target=self._tts_worker_loop, daemon=True)
            t.start()

    # ------------------------------------------------------------------ #
    #  TTS Worker Loop - ElevenLabs First, SAPI Fallback                  #
    # ------------------------------------------------------------------ #
    def _tts_worker_loop(self):
        # Initialize COM for SAPI in this worker thread
        sapi_speaker = None
        try:
            import pythoncom
            import win32com.client
            pythoncom.CoInitialize()
            sapi_speaker = win32com.client.Dispatch("SAPI.SpVoice")
            sapi_speaker.Rate = 1
            sapi_speaker.Volume = 95
            self._sapi = sapi_speaker
            try:
                voices = sapi_speaker.GetVoices()
                for i in range(voices.Count):
                    name = voices.Item(i).GetDescription().lower()
                    if 'david' in name or 'mark' in name or 'george' in name:
                        sapi_speaker.Voice = voices.Item(i)
                        break
            except Exception:
                pass
        except Exception as e:
            print(f"[SAPI Fallback Init Warning]: {e}")

        while True:
            try:
                item = self._tts_queue.get(timeout=1)
                if item is None:
                    break
                if isinstance(item, tuple):
                    text, locked_voice = item
                else:
                    text, locked_voice = item, self.neural_voice
                gen_before = self._play_generation
                spoken = False

                # 1. If user explicitly configured ElevenLabs, try it first
                if self.voice_type == "elevenlabs" and self.elevenlabs_key and self._play_generation == gen_before:
                    try:
                        spoken = self._speak_elevenlabs(text)
                    except Exception as el_err:
                        print(f"[ElevenLabs Warning]: {el_err}")
                        spoken = False

                # 2. Default to 100% Free Unlimited Neural Voice locked per response
                if not spoken and self._play_generation == gen_before:
                    try:
                        spoken = self._speak_neural_edge(text, voice=locked_voice)
                    except Exception as edge_err:
                        print(f"[Neural Voice Warning]: {edge_err}")
                        spoken = False
                
                # 3. If neural failed or offline, fall back to Windows SAPI
                if not spoken and sapi_speaker and self._play_generation == gen_before:
                    try:
                        sapi_speaker.Speak(text, 1)  # SVSFlagsAsync so stop() can purge immediately
                    except Exception as sapi_err:
                        print(f"[SAPI Speak Error]: {sapi_err}")
                        
                self._tts_queue.task_done()
            except queue.Empty:
                continue
            except Exception as e:
                print(f"[TTS Worker Loop Error]: {e}")

    def _clean_for_speech(self, text, max_chars=8000):
        if not text:
            return ""
        t = re.sub(r'<think>[\s\S]*?</think>', '', text, flags=re.IGNORECASE)
        t = re.sub(r'\[\[ACTION:[\s\S]*?(?:\]\]|$)', '', t)
        t = re.sub(r'```[\s\S]*?```', ' The code is displayed on screen. ', t)
        t = _html_stdlib.unescape(t)
        t = t.replace('\\r\\n', ' ').replace('\\n', ' ')
        t = re.sub(r'\\([*_#\[\]`~])', r'\1', t)
        t = re.sub(r'<[^>]+>', ' ', t)
        t = re.sub(r'#+\s*', '', t)
        t = re.sub(r'\*\*(.*?)\*\*', r'\1', t)
        t = re.sub(r'\*(.*?)\*', r'\1', t)
        t = re.sub(r'`(.*?)`', r'\1', t)
        t = re.sub(r'\[(.*?)\]\(.*?\)', r'\1', t)
        t = re.sub(r'https?://\S+', '', t)
        t = re.sub(r'(?:^|\s)[-*•]\s+', ' ', t)
        t = re.sub(r'\s+', ' ', t).strip()
        if not t or not re.search(r'[A-Za-z0-9\u0900-\u097F]', t):
            return ""
        if max_chars and len(t) > max_chars:
            t = t[:max_chars].rsplit(' ', 1)[0].strip()
        return t

    def split_speech_chunks(self, text, first_max=95, chunk_max=300):
        """Splits text at real sentence boundaries in order without cutting words or breaking abbreviations."""
        clean = self._clean_for_speech(text)
        if not clean:
            return []
        # Avoid breaking at decimals (3.14), version tags (v2.0.0), or short numbered bullets (1. )
        sentences = [
            s.strip()
            for s in re.split(
                r'(?<!\bMr)(?<!\bMs)(?<!\bDr)(?<!\bvs)(?<!\be\.g)(?<!\bi\.e)(?<!\b\d)(?<=[.!?।])\s+(?![a-z])',
                clean
            )
            if s.strip()
        ]
        if not sentences:
            sentences = [clean]

        def _split_long_unit(unit, limit):
            if len(unit) <= limit:
                return [unit]
            parts = []
            clauses = [c.strip() for c in re.split(r'(?<=[,;:])\s+', unit) if c.strip()]
            buf = ""
            for c in clauses:
                if len(c) > limit:
                    if buf:
                        parts.append(buf)
                        buf = ""
                    words = c.split()
                    wbuf = ""
                    for w in words:
                        cand = f"{wbuf} {w}".strip() if wbuf else w
                        if len(cand) <= limit:
                            wbuf = cand
                        else:
                            if wbuf:
                                parts.append(wbuf)
                            wbuf = w
                    if wbuf:
                        parts.append(wbuf)
                else:
                    cand = f"{buf} {c}".strip() if buf else c
                    if len(cand) <= limit:
                        buf = cand
                    else:
                        if buf:
                            parts.append(buf)
                        buf = c
            if buf:
                parts.append(buf)
            return parts

        chunks = []
        current = ""
        for sent in sentences:
            limit = first_max if not chunks else chunk_max
            for piece in _split_long_unit(sent, limit):
                cand = f"{current} {piece}".strip() if current else piece
                if len(cand) <= limit:
                    current = cand
                else:
                    if current:
                        chunks.append(current)
                    current = piece
                    limit = chunk_max
        if current:
            chunks.append(current)
        return chunks

    _HINGLISH_LEXICON = {
        "hai", "hain", "hoon", "hu", "ho", "tha", "thi", "the", "ka", "ki", "ke", "ko",
        "se", "mein", "aur", "lekin", "magar", "kyunki", "agar", "toh",
        "bhi", "nahi", "nahin", "mat", "kya", "kaise", "kaisa", "kaisi", "kyu", "kyun",
        "kab", "kahan", "kidhar", "kaun", "kitna", "kitni", "kitne", "bhai", "dost", "yaar",
        "baat", "kaam", "samajh", "samjha", "samjho", "dekho", "dekh", "suno", "suna",
        "bol", "bolo", "bata", "batao", "bataya", "kar", "karo", "karu", "karna", "karta",
        "karti", "karte", "karunga", "karenge", "karega", "hoga", "hogi", "honge", "chahiye",
        "sakta", "sakti", "sakte", "raha", "rahi", "rahe", "gaya", "gayi", "gaye", "diya",
        "liya", "hua", "hui", "huye", "mera", "meri", "mere", "tera", "teri", "tere",
        "tum", "tumhara", "tumhari", "aap", "aapka", "aapki", "hum", "hamara", "hamari",
        "yeh", "woh", "iss", "uss", "sab", "kuch", "koi", "abhi", "aaj", "kal", "phir",
        "bas", "bahut", "bohot", "zyada", "thoda", "thodi", "achha", "accha", "theek",
        "thik", "sahi", "galat", "badhiya", "mast", "bina", "saath", "liye", "wala", "wali",
        "wale", "lagta", "lagti", "dimaag", "dimag", "bakwas", "kharab", "turant", "khud",
        "apna", "apne", "apni", "bilkul", "zaroor", "zaroorat", "chalo", "chal", "rakho",
        "bhej", "milega", "jao", "jayega", "aao", "aaya", "aayi", "waise", "pata", "haan",
        "han", "arre", "arey", "abey", "shukriya", "dhanyavaad", "namaste", "namaskar",
        "samasya", "madad", "bharosa", "jab", "tab", "jaisa", "waisa", "khel", "seekh",
        "banao", "banana", "padega", "padta", "chahta", "chahte", "pehle", "baad", "upar",
        "neeche", "andar", "bahar", "paas", "ekdum", "kaafi", "seedha", "asan"
    }

    @classmethod
    def detect_speech_language(cls, text: str) -> str:
        """Classifies text into 'hi' (Devanagari), 'hinglish' (Roman/Mixed), or 'en' (English)."""
        if not text:
            return "en"
        if re.search(r'[\u0900-\u097F]', text):
            # Presence of Devanagari script alongside Latin also reads cleanly via hi-IN neural
            return "hi"
        words = re.findall(r"[a-zA-Z]+", text.lower())
        if not words:
            return "en"
        hits = [w for w in words if w in cls._HINGLISH_LEXICON]
        distinct_hits = len(set(hits))
        ratio = len(hits) / max(1, len(words))
        # Treat >=2 Roman Hindi markers or >=18% lexical ratio (or single marker on short <=6w phrase) as Hinglish
        if distinct_hits >= 2 or ratio >= 0.18 or (len(words) <= 6 and len(hits) >= 1 and hits[0] in {"haan", "nahi", "nahin", "namaste", "shukriya", "bhai", "yaar", "theek", "accha", "achha", "kya", "kaise", "hai"}):
            return "hinglish"
        return "en"

    def resolve_voice_candidates(self, text: str, base_voice: str = None, lang_hint: str = None, lock_voice: bool = False):
        """Builds an ordered neural voice fallback list preserving gender/preference without falling back to SAPI prematurely."""
        pref = (base_voice or self.neural_voice or "en-US-ChristopherNeural").strip()
        is_female = any(f in pref.lower() for f in ["female", "aria", "sonia", "neerja", "swara"])
        if lock_voice and base_voice:
            lang = (lang_hint or self.detect_speech_language(text)).lower()
            if lang in ("hi", "hi-in", "hinglish", "hi-en"):
                fallback_tail = ["hi-IN-SwaraNeural", "en-IN-NeerjaNeural", "en-IN-PrabhatNeural", "hi-IN-MadhurNeural", "en-US-ChristopherNeural"]
            else:
                fallback_tail = ["en-US-ChristopherNeural", "en-US-AriaNeural", "en-IN-NeerjaNeural", "hi-IN-SwaraNeural"]
            return lang, list(dict.fromkeys([pref] + fallback_tail))

        lang = (lang_hint or "").strip().lower()
        if lang in ("hi", "hi-in"):
            detected = "hi"
        elif lang in ("hinglish", "hi-en"):
            detected = "hinglish"
        else:
            detected = self.detect_speech_language(text)

        if detected == "hi":
            # Devanagari script requires hi-IN neural voices; Swara is consistently lowest-latency & avoids Madhur timeouts
            ordered = ["hi-IN-SwaraNeural", "hi-IN-MadhurNeural"] if is_female else (
                ["hi-IN-MadhurNeural", "hi-IN-SwaraNeural"] if "madhur" in pref.lower() else ["hi-IN-SwaraNeural", "hi-IN-MadhurNeural"]
            )
            return detected, ordered

        if detected == "hinglish":
            # Roman Hinglish: prioritize reliable Indian/Hindi neural voices, keep user gender preference
            if is_female:
                ordered = ["hi-IN-SwaraNeural", "en-IN-NeerjaNeural", "hi-IN-MadhurNeural", "en-US-AriaNeural"]
            else:
                ordered = (
                    ["hi-IN-MadhurNeural", "hi-IN-SwaraNeural", "en-IN-NeerjaNeural", "en-US-ChristopherNeural"]
                    if "madhur" in pref.lower()
                    else ["hi-IN-SwaraNeural", "en-IN-NeerjaNeural", "en-IN-PrabhatNeural", "hi-IN-MadhurNeural", "en-US-ChristopherNeural"]
                )
            return detected, list(dict.fromkeys(ordered))

        # English
        fallback_en = ["en-US-AriaNeural", "en-IN-NeerjaNeural", "hi-IN-SwaraNeural"] if is_female else ["en-US-ChristopherNeural", "en-IN-NeerjaNeural", "hi-IN-SwaraNeural"]
        return "en", list(dict.fromkeys([pref] + fallback_en))

    def _detect_hinglish_voice(self, text, base_voice):
        """Returns the primary neural voice selected for the detected language."""
        _, candidates = self.resolve_voice_candidates(text, base_voice=base_voice)
        return candidates[0] if candidates else (base_voice or self.neural_voice)

    def plan_speech(self, text: str, voice: str = None, lang: str = None) -> dict:
        """Computes response-level chunks, language, primary neural voice, and neural fallbacks so mid-reply voice never drifts."""
        chunks = self.split_speech_chunks(text, first_max=95, chunk_max=200)
        detected, candidates = self.resolve_voice_candidates(text, base_voice=voice, lang_hint=lang)
        return {
            "language": detected,
            "primary_voice": candidates[0] if candidates else (voice or self.neural_voice),
            "fallback_voices": candidates[1:] if len(candidates) > 1 else [],
            "chunks": chunks,
        }

    def _speak_neural_edge(self, text, voice="hi-IN-SwaraNeural"):
        """Generates realistic human speech using Edge Neural TTS with neural candidate fallback before SAPI."""
        audio_bytes, mime, eng, _ = self.synthesize_to_bytes_and_mime(text, voice=voice)
        if audio_bytes and eng != "windows_sapi":
            ext = ".wav" if "wav" in mime else ".mp3"
            temp_audio = os.path.join(tempfile.gettempdir(), f"nova_voice_{int(time.time()*1000)}{ext}")
            try:
                with open(temp_audio, "wb") as f:
                    f.write(audio_bytes)
                self._play_mci(temp_audio)
                return True
            except Exception as e:
                print(f"[Neural Voice Warning]: {e}")
            finally:
                if os.path.exists(temp_audio):
                    try:
                        os.remove(temp_audio)
                    except Exception:
                        pass
        return False

    def _format_edge_rate(self, rate_val=None, default_pct=0) -> str:
        try:
            r = float(rate_val) if rate_val is not None else float(getattr(self, "speech_rate", 1.0))
        except Exception:
            r = 1.0
        r = max(0.5, min(2.0, r))
        pct = int(round((r - 1.0) * 100)) + int(default_pct)
        pct = max(-50, min(100, pct))
        return f"+{pct}%" if pct >= 0 else f"{pct}%"

    def _synthesize_sapi_wav(self, text, rate=None):
        """Offline Windows SAPI WAV synthesis for zero-dependency fallback."""
        clean_text = self._clean_for_speech(text)
        if not clean_text:
            return None
        temp_wav = os.path.join(tempfile.gettempdir(), f"adeet_sapi_{threading.get_ident()}_{int(time.time()*1000)}.wav")
        com_init = False
        try:
            import pythoncom
            import win32com.client
            pythoncom.CoInitialize()
            com_init = True
            speaker = win32com.client.Dispatch("SAPI.SpVoice")
            try:
                r = float(rate) if rate is not None else float(getattr(self, "speech_rate", 1.0))
            except Exception:
                r = 1.0
            speaker.Rate = max(-8, min(8, int(round((r - 1.0) * 8)) + 1))
            speaker.Volume = max(10, min(100, int(round(float(getattr(self, "speech_volume", 1.0)) * 100))))
            stream = win32com.client.Dispatch("SAPI.SpFileStream")
            stream.Open(temp_wav, 3, False)
            speaker.AudioOutputStream = stream
            speaker.Speak(clean_text)
            stream.Close()
            if os.path.exists(temp_wav) and os.path.getsize(temp_wav) > 44:
                with open(temp_wav, "rb") as f:
                    return f.read()
        except Exception as e:
            print(f"[SAPI WAV Fallback Warning]: {e}")
        finally:
            if os.path.exists(temp_wav):
                try:
                    os.remove(temp_wav)
                except Exception:
                    pass
            if com_init:
                try:
                    import pythoncom
                    pythoncom.CoUninitialize()
                except Exception:
                    pass
        return None

    def _ensure_edge_loop(self):
        """Starts a single persistent asyncio event-loop thread so Edge-TTS avoids per-chunk loop/DNS cold start."""
        with self._edge_loop_lock:
            if self._edge_loop is not None and self._edge_loop.is_running():
                return self._edge_loop
            ready = threading.Event()
            loop_holder = {}

            def _runner():
                loop = asyncio.new_event_loop()
                asyncio.set_event_loop(loop)
                loop_holder["loop"] = loop
                ready.set()
                loop.run_forever()

            t = threading.Thread(target=_runner, daemon=True, name="AdeetEdgeTTSLoop")
            t.start()
            ready.wait(timeout=2.0)
            self._edge_loop = loop_holder.get("loop")
            self._edge_loop_thread = t
            return self._edge_loop

    def _run_edge_coro(self, coro_factory, timeout_sec: float):
        loop = self._ensure_edge_loop()
        if loop is None:
            return asyncio.run(coro_factory(None))

        async def _inner():
            if self._edge_connector is None or self._edge_connector.closed:
                import aiohttp
                self._edge_connector = aiohttp.TCPConnector(limit=8, keepalive_timeout=60, ttl_dns_cache=300)
            return await asyncio.wait_for(coro_factory(self._edge_connector), timeout=timeout_sec)

        fut = asyncio.run_coroutine_threadsafe(_inner(), loop)
        return fut.result(timeout=timeout_sec + 1.0)

    def _cache_get_audio(self, key: tuple):
        with self._audio_cache_lock:
            item = self._audio_cache.get(key)
            if item is not None:
                self._audio_cache.move_to_end(key)
                return dict(item)
        return None

    def _cache_put_audio(self, key: tuple, payload: dict):
        if not payload or not payload.get("audio"):
            return
        with self._audio_cache_lock:
            self._audio_cache[key] = dict(payload)
            self._audio_cache.move_to_end(key)
            while len(self._audio_cache) > self._audio_cache_max:
                self._audio_cache.popitem(last=False)

    def synthesize_detailed(self, text, voice=None, lang=None, lock_voice=False, rate=None, timeout=5.0):
        """Synthesizes speech quickly using warm Edge-TTS connections + bounded LRU cache + fast local SAPI fallback."""
        t0 = time.perf_counter()
        clean_text = self._clean_for_speech(text)
        if not clean_text:
            return {"audio": None, "mime": "", "engine": "none", "ms": 0.0, "voice": "", "language": "en", "fallback_used": False, "fallback_reason": "empty_text", "cache_hit": False}

        detected_lang, candidates = self.resolve_voice_candidates(clean_text, base_voice=voice, lang_hint=lang, lock_voice=lock_voice)
        primary_voice = candidates[0] if candidates else (voice or self.neural_voice)
        norm_rate = round(float(rate), 2) if rate is not None else round(float(getattr(self, "speech_rate", 1.0)), 2)
        cache_key = (clean_text, primary_voice, norm_rate, self.voice_type)
        cached = self._cache_get_audio(cache_key)
        if cached:
            cached["ms"] = round((time.perf_counter() - t0) * 1000, 1)
            cached["cache_hit"] = True
            return cached

        if self.voice_type == "elevenlabs" and self.elevenlabs_key and not ("..." in self.elevenlabs_key and len(self.elevenlabs_key) <= 24):
            try:
                url = f"https://api.elevenlabs.io/v1/text-to-speech/{self.elevenlabs_voice_id}/stream"
                headers = {"xi-api-key": self.elevenlabs_key, "Content-Type": "application/json"}
                payload = {"text": clean_text, "model_id": "eleven_turbo_v2_5", "voice_settings": {"stability": 0.5, "similarity_boost": 0.8}}
                r = requests.post(url, headers=headers, json=payload, timeout=timeout)
                if r.status_code == 200 and len(r.content) > 256:
                    out_el = {
                        "audio": r.content, "mime": "audio/mpeg", "engine": "elevenlabs",
                        "ms": round((time.perf_counter() - t0) * 1000, 1),
                        "voice": self.elevenlabs_voice_id, "language": detected_lang,
                        "fallback_used": False, "fallback_reason": "", "cache_hit": False,
                    }
                    self._cache_put_audio(cache_key, out_el)
                    return out_el
            except Exception as el_err:
                print(f"[ElevenLabs Synth Warning]: {el_err}")

        last_err = ""
        now_ts = time.time()
        in_neural_cooldown = (now_ts < getattr(self, "_edge_cooldown_until", 0.0))
        if self.voice_type != "sapi" and in_neural_cooldown:
            last_err = self._edge_last_err or "neural_timeout_cooldown"
        elif self.voice_type != "sapi":
            try:
                import edge_tts

                neural_budget_sec = max(2.2, min(3.2, float(timeout)))
                neural_deadline = time.perf_counter() + neural_budget_sec
                for idx_c, cand_voice in enumerate(candidates[:2]):
                    rem = neural_deadline - time.perf_counter()
                    if idx_c > 0 and rem < 1.2:
                        break
                    per_timeout = max(1.6, min(2.4 if idx_c == 0 else 1.8, rem))
                    base_pct = 0 if ("IN" in cand_voice or "Madhur" in cand_voice or "Swara" in cand_voice or "Neerja" in cand_voice or "Prabhat" in cand_voice) else 8
                    v_rate = self._format_edge_rate(rate, default_pct=base_pct)

                    def _make_coro(v_n, v_r, t_lim):
                        async def _stream_collect(connector):
                            communicate = edge_tts.Communicate(
                                clean_text,
                                v_n,
                                rate=v_r,
                                connector=connector,
                                connect_timeout=1.5,
                                receive_timeout=max(2, int(math.ceil(t_lim))),
                            )
                            buf = io.BytesIO()
                            async for chunk in communicate.stream():
                                if chunk.get("type") == "audio" and chunk.get("data"):
                                    buf.write(chunk["data"])
                            return buf.getvalue()
                        return _stream_collect

                    try:
                        audio_bytes = self._run_edge_coro(_make_coro(cand_voice, v_rate, per_timeout), timeout_sec=per_timeout)
                        if audio_bytes and len(audio_bytes) > 256:
                            self._edge_cooldown_until = 0.0
                            self._edge_last_err = ""
                            gen_ms = round((time.perf_counter() - t0) * 1000, 1)
                            print(f"[VoiceTiming] engine=edge_tts voice={cand_voice} chars={len(clean_text)} ms={gen_ms}")
                            out_edge = {
                                "audio": audio_bytes, "mime": "audio/mpeg", "engine": "edge_tts",
                                "ms": gen_ms,
                                "voice": cand_voice, "language": detected_lang,
                                "fallback_used": False, "fallback_reason": "", "cache_hit": False,
                            }
                            self._cache_put_audio(cache_key, out_edge)
                            return out_edge
                    except Exception as e:
                        last_err = f"{cand_voice}: {type(e).__name__}"
                        print(f"[VoiceTiming] neural_retry voice={cand_voice} err={type(e).__name__}")
                if last_err:
                    self._edge_last_err = f"neural_cooldown({last_err})"
                    self._edge_cooldown_until = time.time() + 60.0
            except Exception as e:
                last_err = type(e).__name__
                self._edge_last_err = f"neural_unavailable({last_err})"
                self._edge_cooldown_until = time.time() + 60.0
                print(f"[VoiceTiming] neural_unavailable err={last_err} -> sapi_fallback")

        wav_bytes = self._synthesize_sapi_wav(clean_text, rate=rate)
        if wav_bytes and wav_bytes[:4] == b"RIFF":
            out_sapi = {
                "audio": wav_bytes, "mime": "audio/wav", "engine": "windows_sapi",
                "ms": round((time.perf_counter() - t0) * 1000, 1),
                "voice": "windows_sapi", "language": detected_lang,
                "fallback_used": (self.voice_type != "sapi"),
                "fallback_reason": last_err or ("sapi_mode" if self.voice_type == "sapi" else "offline_sapi"),
                "cache_hit": False,
            }
            self._cache_put_audio(cache_key, out_sapi)
            return out_sapi
        return {
            "audio": None, "mime": "", "engine": "failed",
            "ms": round((time.perf_counter() - t0) * 1000, 1),
            "voice": "", "language": detected_lang,
            "fallback_used": True, "fallback_reason": last_err or "tts_unavailable", "cache_hit": False,
        }

    def synthesize_to_bytes_and_mime(self, text, voice=None, timeout=9.0):
        """Synthesizes speech cleanly with Edge Neural TTS and offline SAPI WAV fallback."""
        res = self.synthesize_detailed(text, voice=voice, timeout=timeout)
        self.last_synth_meta = {
            "voice": res["voice"],
            "language": res["language"],
            "fallback_used": res["fallback_used"],
            "fallback_reason": res["fallback_reason"],
        }
        return res["audio"], res["mime"], res["engine"], res["ms"]

    def synthesize_to_bytes(self, text, voice=None):
        """Backward-compatible wrapper returning audio bytes."""
        data, _, _, _ = self.synthesize_to_bytes_and_mime(text, voice=voice)
        return data

    def stream_tts_chunks(self, text, voice=None, rate=None, timeout=8.0):
        """Yields (chunk_bytes, mimetype, engine) incrementally as audio frames arrive."""
        clean_text = self._clean_for_speech(text)
        if not clean_text:
            return
        active_voice = self._detect_hinglish_voice(clean_text, voice or self.neural_voice)
        base_pct = 0 if ("IN" in active_voice or "Madhur" in active_voice or "Swara" in active_voice) else 10
        rate = self._format_edge_rate(rate, default_pct=base_pct)
        gen_id = self._play_generation

        chunk_q: queue.Queue = queue.Queue()
        err_holder: list = []

        def _producer():
            try:
                import edge_tts

                async def _pump():
                    communicate = edge_tts.Communicate(clean_text, active_voice, rate=rate)
                    agen = communicate.stream()
                    try:
                        async for chunk in agen:
                            if self._play_generation != gen_id:
                                break
                            if chunk.get("type") == "audio" and chunk.get("data"):
                                chunk_q.put(("audio/mpeg", "edge_tts", chunk["data"]))
                    finally:
                        try:
                            await agen.aclose()
                        except Exception:
                            pass
                        await asyncio.sleep(0)

                asyncio.run(asyncio.wait_for(_pump(), timeout=timeout))
            except Exception as e:
                err_holder.append(e)
            finally:
                chunk_q.put(None)

        threading.Thread(target=_producer, daemon=True).start()
        yielded = False
        while True:
            if self._play_generation != gen_id:
                break
            try:
                item = chunk_q.get(timeout=timeout + 1.0)
            except queue.Empty:
                break
            if item is None:
                break
            mime, eng, data = item
            yielded = True
            yield data, mime, eng

        if not yielded and self._play_generation == gen_id:
            wav_bytes = self._synthesize_sapi_wav(clean_text, rate=rate)
            if wav_bytes and wav_bytes[:4] == b"RIFF":
                yield wav_bytes, "audio/wav", "windows_sapi"

    def _play_mci(self, audio_path):
        """Plays audio via Windows native winmm.dll MCI player safely."""
        alias = "adeet_tts_playback"
        winmm = ctypes.windll.winmm
        winmm.mciSendStringW(f'close {alias}', None, 0, None)
        res_open = winmm.mciSendStringW(f'open "{audio_path}" type mpegvideo alias {alias}', None, 0, None)
        if res_open == 0:
            try:
                winmm.mciSendStringW(f'play {alias} wait', None, 0, None)
            finally:
                winmm.mciSendStringW(f'close {alias}', None, 0, None)

    def stop(self):
        """Immediately aborts current playback, cancels active streams, and clears queued speech."""
        self._play_generation += 1
        try:
            while not self._tts_queue.empty():
                try:
                    self._tts_queue.get_nowait()
                    self._tts_queue.task_done()
                except Exception:
                    break
            winmm = ctypes.windll.winmm
            winmm.mciSendStringW('stop adeet_tts_playback', None, 0, None)
            winmm.mciSendStringW('close adeet_tts_playback', None, 0, None)
            if hasattr(self, '_sapi') and self._sapi:
                try:
                    self._sapi.Speak("", 2)
                except Exception:
                    pass
            return {"status": "success", "message": "Voice playback stopped"}
        except Exception as e:
            return {"status": "error", "message": str(e)}

    def _speak_elevenlabs(self, text):
        """Generates audio via ElevenLabs Turbo v2.5 and plays via native Windows MCI."""
        if not self.elevenlabs_key:
            return False
        url = f"https://api.elevenlabs.io/v1/text-to-speech/{self.elevenlabs_voice_id}"
        headers = {
            "xi-api-key": self.elevenlabs_key,
            "Content-Type": "application/json"
        }
        payload = {
            "text": text,
            "model_id": "eleven_turbo_v2_5",
            "voice_settings": {
                "stability": 0.5,
                "similarity_boost": 0.8
            }
        }
        response = requests.post(url, headers=headers, json=payload, timeout=10)
        if response.status_code == 200 and len(response.content) > 1000:
            temp_mp3 = os.path.join(tempfile.gettempdir(), f"jarvis_el_{int(time.time()*1000)}.mp3")
            try:
                with open(temp_mp3, "wb") as f:
                    f.write(response.content)
                self._play_mci(temp_mp3)
            finally:
                if os.path.exists(temp_mp3):
                    try:
                        os.remove(temp_mp3)
                    except Exception:
                        pass
            return True
        print(f"[ElevenLabs API returned {response.status_code}]: {response.text[:120]}")
        return False

    def speak_async(self, text):
        """Queue sentence chunks cleanly after interrupting stale speech with one consistent voice plan across all chunks."""
        if not self.enabled or not text:
            return
        self.stop()
        plan = self.plan_speech(text)
        chunks = plan.get("chunks") or []
        if not chunks:
            return
        self._locked_async_voice = plan.get("primary_voice") or self.neural_voice
        self._ensure_tts_worker()
        for ch in chunks:
            try:
                self._tts_queue.put((ch, self._locked_async_voice), timeout=0.5)
            except queue.Full:
                break

    # ------------------------------------------------------------------ #
    #  Microphone - Stoppable Native MCI + Browser WAV Transcription     #
    # ------------------------------------------------------------------ #
    def check_audio_input_device(self):
        """Checks whether a physical/virtual Windows waveform input device is available."""
        try:
            cnt = int(ctypes.windll.winmm.waveInGetNumDevs())
            return {
                "status": "success",
                "available": cnt > 0,
                "device_count": cnt,
                "error": "" if cnt > 0 else "No active microphone device detected on this system.",
            }
        except Exception as e:
            return {"status": "error", "available": False, "device_count": 0, "error": str(e)}

    def _wav_energy_rms(self, wav_bytes: bytes) -> float:
        """Computes PCM16 RMS level from WAV bytes to reject pure silence fast."""
        try:
            with wave.open(io.BytesIO(wav_bytes), "rb") as w:
                if w.getsampwidth() != 2 or w.getnframes() < 800:
                    return 0.0
                raw = w.readframes(w.getnframes())
            samples = array.array("h")
            samples.frombytes(raw)
            if not samples:
                return 0.0
            step = max(1, len(samples) // 8000)
            sub = samples[::step]
            mean_sq = sum(s * s for s in sub) / len(sub)
            return math.sqrt(mean_sq)
        except Exception:
            return 999.0  # Unknown container (e.g. WebM): skip PCM silence short-circuit

    def _transcribe_wav_file(self, wav_path: str, wav_bytes: bytes = None) -> dict:
        if wav_bytes is not None and wav_bytes[:4] == b"RIFF":
            rms = self._wav_energy_rms(wav_bytes)
            if rms < 22.0:
                return {"status": "silence", "text": "", "engine": "rms_vad", "error": "No speech detected (silence)."}

        text = ""
        used_engine = "none"
        self._ensure_whisper()
        if WHISPER_AVAILABLE and self.whisper_model:
            try:
                whisper_input = wav_path
                try:
                    import numpy as np
                    with wave.open(wav_path, "rb") as wf:
                        nch = wf.getnchannels()
                        sw = wf.getsampwidth()
                        sr = wf.getframerate()
                        frames = wf.readframes(wf.getnframes())
                    if sw == 2 and frames:
                        arr = np.frombuffer(frames, dtype=np.int16).astype(np.float32) / 32768.0
                        if nch > 1:
                            arr = arr.reshape(-1, nch).mean(axis=1)
                        if sr != 16000 and len(arr) > 1:
                            target_len = max(1, int(round(len(arr) * 16000.0 / sr)))
                            arr = np.interp(np.linspace(0, len(arr) - 1, target_len), np.arange(len(arr)), arr).astype(np.float32)
                        whisper_input = arr
                except Exception:
                    whisper_input = wav_path
                segments, _ = self.whisper_model.transcribe(whisper_input, beam_size=5)
                text = " ".join(s.text for s in segments).strip()
                if text:
                    used_engine = "local_whisper"
            except Exception as w_err:
                print(f"[Whisper Transcribe Error]: {w_err}")

        if not text:
            try:
                import speech_recognition as sr
                recognizer = sr.Recognizer()
                with sr.AudioFile(wav_path) as source:
                    audio_data = recognizer.record(source)
                text = recognizer.recognize_google(audio_data)
                if text:
                    used_engine = "google_stt"
            except Exception:
                pass

        if text:
            return {"status": "success", "text": text, "engine": used_engine}
        return {"status": "silence", "text": "", "engine": used_engine, "error": "No speech could be recognized."}

    def transcribe_audio_bytes(self, audio_bytes: bytes, content_type: str = "audio/wav") -> dict:
        """Transcribes uploaded WAV/WebM audio bytes synchronously with silence detection."""
        if not audio_bytes or len(audio_bytes) < 256:
            return {"status": "empty", "text": "", "error": "Empty audio capture received."}
        ext = ".webm" if "webm" in (content_type or "").lower() else (".ogg" if "ogg" in (content_type or "").lower() else ".wav")
        temp_audio = os.path.join(tempfile.gettempdir(), f"adeet_upload_{threading.get_ident()}_{int(time.time()*1000)}{ext}")
        try:
            with open(temp_audio, "wb") as f:
                f.write(audio_bytes)
            return self._transcribe_wav_file(temp_audio, wav_bytes=audio_bytes if ext == ".wav" else None)
        except Exception as e:
            return {"status": "error", "text": "", "error": str(e)}
        finally:
            if os.path.exists(temp_audio):
                try:
                    os.remove(temp_audio)
                except Exception:
                    pass

    def start_listening(self, timeout=30):
        with self._listen_lock:
            if self._is_listening:
                return {"status": "busy", "text": "", "error": "Microphone recording is already active."}
            if getattr(self, "echo_protection", True) and getattr(self, "_is_speaking_now", False):
                return {"status": "echo_protected", "text": "", "error": "Echo protection muted mic while TTS is speaking."}
            dev_info = self.check_audio_input_device()
            if not dev_info.get("available"):
                return {"status": "error", "text": "", "error": dev_info.get("error", "No microphone detected.")}
            self._is_listening = True
            self._listen_cancelled = False
            self._listen_stop_event.clear()
            self._listen_session_id += 1
            sid = self._listen_session_id
            self._listen_result = {"status": "listening", "text": "", "session_id": sid}
        threading.Thread(target=self._do_listen, args=(timeout, sid), daemon=True).start()
        return {"status": "listening", "text": "", "session_id": sid}

    def stop_listening(self, cancel: bool = False):
        """Immediately stops or cancels an active MCI recording session."""
        with self._listen_lock:
            self._listen_cancelled = bool(cancel)
            self._listen_stop_event.set()
            was_listening = self._is_listening
        return {"status": "cancelled" if cancel else ("stopping" if was_listening else "idle")}

    _VIRTUAL_MIC_RE = re.compile(
        r"(voicemod|virtual|vb-audio|cable\s+output|stereo\s+mix|loopback|what\s+u\s+hear)",
        re.IGNORECASE,
    )

    def _ordered_input_candidates(self):
        devs = (self.list_audio_devices() or {}).get("inputs") or []
        if not devs:
            return [{"index": 0, "name": "Default Audio Input"}]
        hw = [d for d in devs if not self._VIRTUAL_MIC_RE.search(d.get("name") or "")]
        virt = [d for d in devs if self._VIRTUAL_MIC_RE.search(d.get("name") or "")]
        ordered = hw + virt
        pref = getattr(self, "preferred_input_device", None)
        if pref is not None:
            preferred = [d for d in ordered if d.get("index") == pref]
            rest = [d for d in ordered if d.get("index") != pref]
            ordered = preferred + rest
        return ordered

    def _pcm16_to_wav_bytes(self, pcm_bytes: bytes, sample_rate: int = 16000) -> bytes:
        buf = io.BytesIO()
        with wave.open(buf, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(sample_rate)
            wf.writeframes(pcm_bytes)
        return buf.getvalue()

    def _capture_wavein_pcm16(
        self,
        device_id: int,
        max_sec: float,
        stop_event: threading.Event,
        stop_on_silence: bool = True,
        silence_end_sec: float = 1.15,
        dead_probe_sec: float = 0.75,
    ):
        """Captures 16kHz mono PCM16 directly from Windows waveIn device_id with VAD auto-stop."""
        class _WAVEFORMATEX(ctypes.Structure):
            _fields_ = [
                ("wFormatTag", ctypes.c_uint16),
                ("nChannels", ctypes.c_uint16),
                ("nSamplesPerSec", ctypes.c_uint32),
                ("nAvgBytesPerSec", ctypes.c_uint32),
                ("nBlockAlign", ctypes.c_uint16),
                ("wBitsPerSample", ctypes.c_uint16),
                ("cbSize", ctypes.c_uint16),
            ]

        class _WAVEHDR(ctypes.Structure):
            _fields_ = [
                ("lpData", ctypes.c_void_p),
                ("dwBufferLength", ctypes.c_uint32),
                ("dwBytesRecorded", ctypes.c_uint32),
                ("dwUser", ctypes.c_void_p),
                ("dwFlags", ctypes.c_uint32),
                ("dwLoops", ctypes.c_uint32),
                ("lpNext", ctypes.c_void_p),
                ("reserved", ctypes.c_void_p),
            ]

        winmm = ctypes.windll.winmm
        fmt = _WAVEFORMATEX(1, 1, 16000, 32000, 2, 16, 0)
        h_in = ctypes.c_void_p()
        if winmm.waveInOpen(ctypes.byref(h_in), int(device_id), ctypes.byref(fmt), 0, 0, 0) != 0:
            return b"", 0.0, 0, False

        chunk_samples = 4000  # 250ms @ 16kHz
        chunk_bytes = chunk_samples * 2
        pcm_parts = []
        max_rms = 0.0
        max_peak = 0
        heard_speech = False
        last_speech_ts = time.monotonic()
        start_ts = time.monotonic()
        deadline = start_ts + max(0.5, min(60.0, float(max_sec)))
        dead_device = False

        try:
            winmm.waveInStart(h_in)
            while time.monotonic() < deadline and not stop_event.is_set():
                buf = (ctypes.c_int16 * chunk_samples)()
                hdr = _WAVEHDR(ctypes.addressof(buf), chunk_bytes, 0, 0, 0, 0, 0, 0)
                if winmm.waveInPrepareHeader(h_in, ctypes.byref(hdr), ctypes.sizeof(hdr)) != 0:
                    break
                winmm.waveInAddBuffer(h_in, ctypes.byref(hdr), ctypes.sizeof(hdr))
                step_deadline = time.monotonic() + 0.45
                while time.monotonic() < step_deadline and not stop_event.is_set():
                    if hdr.dwFlags & 0x00000001:  # WHDR_DONE
                        break
                    stop_event.wait(0.02)
                if not (hdr.dwFlags & 0x00000001):
                    winmm.waveInStop(h_in)
                    winmm.waveInReset(h_in)
                winmm.waveInUnprepareHeader(h_in, ctypes.byref(hdr), ctypes.sizeof(hdr))
                rec_bytes = int(hdr.dwBytesRecorded or 0)
                if rec_bytes >= 2:
                    raw = ctypes.string_at(ctypes.addressof(buf), rec_bytes)
                    pcm_parts.append(raw)
                    samples = array.array("h")
                    samples.frombytes(raw)
                    if samples:
                        chunk_rms = math.sqrt(sum(s * s for s in samples) / len(samples))
                        chunk_peak = max(abs(s) for s in samples)
                        if chunk_rms > max_rms:
                            max_rms = chunk_rms
                        if chunk_peak > max_peak:
                            max_peak = chunk_peak
                        if chunk_rms >= 38.0 or chunk_peak >= 240:
                            heard_speech = True
                            last_speech_ts = time.monotonic()
                if dead_probe_sec and (time.monotonic() - start_ts) >= dead_probe_sec and max_peak <= 6:
                    dead_device = True
                    break
                if stop_on_silence and heard_speech and (time.monotonic() - last_speech_ts) >= silence_end_sec:
                    break
                if stop_event.is_set():
                    break
                if not (hdr.dwFlags & 0x00000001):
                    winmm.waveInStart(h_in)
        finally:
            try:
                winmm.waveInStop(h_in)
                winmm.waveInReset(h_in)
                winmm.waveInClose(h_in)
            except Exception:
                pass

        return b"".join(pcm_parts), max_rms, max_peak, dead_device

    def _capture_best_wav(self, max_sec: float, stop_event: threading.Event, stop_on_silence: bool = True):
        candidates = self._ordered_input_candidates()
        best_pcm, best_rms, best_dev = b"", 0.0, candidates[0]
        for idx_pos, dev in enumerate(candidates):
            has_next = idx_pos < (len(candidates) - 1)
            probe = 0.75 if (has_next and max_sec >= 1.4) else 0.0
            pcm, rms, peak, dead = self._capture_wavein_pcm16(
                device_id=int(dev.get("index", 0)),
                max_sec=max_sec,
                stop_event=stop_event,
                stop_on_silence=stop_on_silence,
                dead_probe_sec=probe,
            )
            if pcm and rms >= best_rms:
                best_pcm, best_rms, best_dev = pcm, rms, dev
            if not dead and (peak > 8 or not has_next):
                break
            if stop_event.is_set():
                break
        wav_bytes = self._pcm16_to_wav_bytes(best_pcm, 16000) if best_pcm else b""
        return wav_bytes, best_rms, best_dev

    def _do_listen(self, timeout, sid=None):
        temp_wav = os.path.join(tempfile.gettempdir(), f"jarvis_mic_{int(time.time()*1000)}.wav")
        try:
            if sid is not None and self._listen_session_id != sid:
                return
            wav_bytes, _rms, used_dev = self._capture_best_wav(
                max_sec=float(timeout or 25),
                stop_event=self._listen_stop_event,
                stop_on_silence=False,
            )
            if self._listen_cancelled:
                self._listen_result = {"status": "cancelled", "text": "", "error": "Recording cancelled."}
                return
            if wav_bytes and len(wav_bytes) > 500:
                with open(temp_wav, "wb") as f:
                    f.write(wav_bytes)
                res = self._transcribe_wav_file(temp_wav, wav_bytes=wav_bytes)
                res["device"] = used_dev.get("name", "")
                self._listen_result = res
            else:
                self._listen_result = {"status": "silence", "text": "", "error": "Empty recording captured."}
        except Exception as e:
            print(f"[Mic Exception]: {e}")
            self._listen_result = {"status": "error", "text": "", "error": str(e)}
        finally:
            if os.path.exists(temp_wav):
                try:
                    os.remove(temp_wav)
                except Exception:
                    pass
            with self._listen_lock:
                self._is_listening = False

    def listen_command_sync(self, timeout: float = 8.0) -> dict:
        """Synchronously captures a single spoken command with auto-VAD and transcribes locally."""
        with self._listen_lock:
            if self._is_listening:
                return {"status": "busy", "text": "", "error": "Microphone recording is already active."}
            if getattr(self, "echo_protection", True) and getattr(self, "_is_speaking_now", False):
                return {"status": "echo_protected", "text": "", "error": "Echo protection muted mic while AI voice is speaking."}
            dev_info = self.check_audio_input_device()
            if not dev_info.get("available"):
                return {"status": "error", "text": "", "error": dev_info.get("error", "No microphone detected.")}
            self._is_listening = True
            self._listen_cancelled = False
            self._listen_stop_event.clear()
            self._listen_session_id += 1

        temp_wav = os.path.join(tempfile.gettempdir(), f"adeet_cmd_{int(time.time()*1000)}.wav")
        try:
            wav_bytes, _rms, used_dev = self._capture_best_wav(
                max_sec=max(1.5, min(20.0, float(timeout or 8.0))),
                stop_event=self._listen_stop_event,
                stop_on_silence=True,
            )
            if self._listen_cancelled:
                return {"status": "cancelled", "text": "", "error": "Listening cancelled."}
            if not wav_bytes or len(wav_bytes) <= 500:
                return {"status": "silence", "text": "", "error": "Empty recording captured.", "device": used_dev.get("name", "")}
            with open(temp_wav, "wb") as f:
                f.write(wav_bytes)
            res = self._transcribe_wav_file(temp_wav, wav_bytes=wav_bytes)
            res["device"] = used_dev.get("name", "")
            return res
        except Exception as e:
            return {"status": "error", "text": "", "error": str(e)}
        finally:
            if os.path.exists(temp_wav):
                try:
                    os.remove(temp_wav)
                except Exception:
                    pass
            with self._listen_lock:
                self._is_listening = False

    def _do_listen_sync(self, timeout=5):
        """Synchronously records audio from mic and transcribes via Local Whisper or fallback."""
        res = self.listen_command_sync(timeout=timeout)
        return {"text": res.get("text", ""), "engine": res.get("engine", "none"), "error": res.get("error", "")}

    def voice_to_voice_turn(self, duration=5, ai_engine=None, mode=None):
        """
        Executes an end-to-end local Voice-to-Voice turn:
        1. Listens to microphone audio cleanly.
        2. Transcribes via local Faster-Whisper or Google STT fallback.
        3. Generates AI reply in active mode persona.
        4. Synthesizes and plays back speech via Neural TTS / SAPI fallback.
        """
        rec_res = self._do_listen_sync(timeout=duration)
        user_speech = rec_res.get("text", "").strip()

        if not user_speech:
            return {
                "status": "silence",
                "message": rec_res.get("error") or "No voice detected. Please speak into the microphone.",
                "transcript": "",
                "reply": "",
                "engine": rec_res.get("engine", "none")
            }

        reply_text = ""
        provider = "Local Core"
        model = "v14.3"

        if ai_engine:
            resp = ai_engine.generate_response(user_speech, mode=mode)
            reply_text = resp.get("reply", "")
            provider = resp.get("provider", "Adeet AI")
            model = resp.get("model", "Neural Core")
            self.speak_async(reply_text)

        return {
            "status": "success",
            "transcript": user_speech,
            "reply": reply_text,
            "engine": rec_res.get("engine", "local_whisper"),
            "provider": provider,
            "model": model,
            "mode": mode or "normal"
        }

    def get_listen_result(self):
        return {"is_listening": self._is_listening, **self._listen_result}

    def list_audio_devices(self):
        """Enumerates Windows WinMM input microphones and output speakers without extra binary deps."""
        inputs, outputs = [], []
        try:
            in_cnt = int(ctypes.windll.winmm.waveInGetNumDevs())
            out_cnt = int(ctypes.windll.winmm.waveOutGetNumDevs())
            class _WAVEINCAPSW(ctypes.Structure):
                _fields_ = [("wMid", ctypes.c_uint16), ("wPid", ctypes.c_uint16), ("vDriverVersion", ctypes.c_uint32),
                            ("szPname", ctypes.c_wchar * 32), ("dwFormats", ctypes.c_uint32), ("wChannels", ctypes.c_uint16), ("wReserved1", ctypes.c_uint16)]
            class _WAVEOUTCAPSW(ctypes.Structure):
                _fields_ = [("wMid", ctypes.c_uint16), ("wPid", ctypes.c_uint16), ("vDriverVersion", ctypes.c_uint32),
                            ("szPname", ctypes.c_wchar * 32), ("dwFormats", ctypes.c_uint32), ("wChannels", ctypes.c_uint16),
                            ("wReserved1", ctypes.c_uint16), ("dwSupport", ctypes.c_uint32)]
            for i in range(in_cnt):
                cap = _WAVEINCAPSW()
                if ctypes.windll.winmm.waveInGetDevCapsW(i, ctypes.byref(cap), ctypes.sizeof(cap)) == 0:
                    inputs.append({"index": i, "name": cap.szPname.strip(), "channels": cap.wChannels})
            for i in range(out_cnt):
                cap = _WAVEOUTCAPSW()
                if ctypes.windll.winmm.waveOutGetDevCapsW(i, ctypes.byref(cap), ctypes.sizeof(cap)) == 0:
                    outputs.append({"index": i, "name": cap.szPname.strip(), "channels": cap.wChannels})
        except Exception:
            pass
        return {
            "status": "success",
            "inputs": inputs,
            "outputs": outputs,
            "echo_protection": getattr(self, "echo_protection", True),
            "speech_rate": self.speech_rate,
            "speech_volume": self.speech_volume,
            "neural_voice": self.neural_voice,
        }

    def compute_wav_amplitude_envelope(self, wav_bytes: bytes, bins: int = 24):
        """Returns normalized 0.0-1.0 amplitude bars from WAV PCM16 for lip-sync ring animation."""
        try:
            with wave.open(io.BytesIO(wav_bytes), "rb") as w:
                if w.getsampwidth() != 2 or w.getnframes() <= 0:
                    return []
                raw = w.readframes(w.getnframes())
            samples = array.array("h")
            samples.frombytes(raw)
            if not samples:
                return []
            chunk_sz = max(1, len(samples) // max(1, bins))
            out = []
            for start in range(0, len(samples), chunk_sz):
                seg = samples[start:start + chunk_sz]
                if not seg:
                    continue
                rms = math.sqrt(sum(s * s for s in seg) / len(seg))
                out.append(round(min(1.0, rms / 12000.0), 3))
            return out[:bins]
        except Exception:
            return []

    def test_microphone(self, duration_sec: float = 1.2):
        """Captures a short temporary audio snippet from best hardware mic, measures RMS level, and discards."""
        dev = self.check_audio_input_device()
        if not dev.get("available"):
            return {"status": "error", "available": False, "rms": 0.0, "message": dev.get("error")}
        try:
            evt = threading.Event()
            wav_bytes, rms_val, used_dev = self._capture_best_wav(
                max_sec=max(0.5, min(3.0, float(duration_sec))),
                stop_event=evt,
                stop_on_silence=False,
            )
            rms = round(float(self._wav_energy_rms(wav_bytes) if wav_bytes else rms_val), 1)
            env = self.compute_wav_amplitude_envelope(wav_bytes, bins=16) if wav_bytes else []
            return {
                "status": "success",
                "available": True,
                "device_count": dev.get("device_count", 1),
                "device_name": used_dev.get("name", ""),
                "rms": rms,
                "signal_detected": rms >= 22.0,
                "envelope": env,
            }
        except Exception as e:
            return {"status": "error", "available": False, "rms": 0.0, "message": str(e)}
