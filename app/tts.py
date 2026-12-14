"""Pronunciation (text-to-speech) with two engines:
- "windows": the voices built into Windows (SAPI / OneCore). Free, offline, instant.
- "gemini":  Gemini TTS over REST (natural voice). Audio is cached as WAV files,
             so replaying the same text is free and instant.
Only one thing plays at a time; `on_state(playing, error)` reports changes
(called from background threads)."""
import base64
import hashlib
import http.client
import json
import logging
import queue
import ssl
import threading
import time
import wave
import winsound
from pathlib import Path

API_HOST = "generativelanguage.googleapis.com"
LCID = {"409": "en-us", "809": "en-gb", "421": "id"}  # SAPI "Language" attribute -> our codes
GEMINI_VOICES = ["Kore", "Puck", "Charon", "Aoede", "Iapetus", "Erinome", "Achird", "Sulafat"]
WIN_SLOW_RATE = -3  # SAPI rate for the 0.75x speed (range -10..10)
CACHE_LIMIT = 400   # cached Gemini clips to keep


class TTSError(Exception):
    pass


class Speaker:
    def __init__(self, api_key: str, cache_dir: Path, on_state=lambda playing, error=None: None):
        self.api_key = api_key
        self.cache_dir = cache_dir
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.on_state = on_state
        self.win_langs: set[str] = set()  # e.g. {"en-us", "en-gb"}; "id" if an Indonesian voice is installed
        self._q: queue.Queue = queue.Queue()
        self._gen = 0  # bumps on every speak/stop: late results of older requests are dropped
        self._lock = threading.Lock()
        self._ready = threading.Event()
        threading.Thread(target=self._loop, name="tts", daemon=True).start()
        self._ready.wait(3)

    # ---------- public ----------

    def has_windows_voice(self, lang: str) -> bool:
        return any(code.startswith(lang) for code in self.win_langs)

    def speak(self, text: str, lang: str, engine: str = "windows", accent: str = "us", slow: bool = False,
              gemini_model: str = "gemini-3.8-flash-lite-tts", gemini_voice: str = "Kore"):
        """lang: "en" or "id". Falls back between engines when one can't be used."""
        text = " ".join((text or "").split())
        if not text:
            return
        gen = self._next_gen()
        use_gemini = engine == "gemini" or not self.has_windows_voice(lang)
        if use_gemini and not self.api_key:
            if self.has_windows_voice(lang):
                use_gemini = False
            else:
                self.on_state(False, "Tidak ada suara Windows untuk bahasa ini dan API key belum diatur.")
                return
        if not use_gemini:
            self._q.put(("sapi", gen, text, lang, accent, slow))
            return
        self._q.put(("halt",))  # silence whatever is playing while the new clip loads
        self.on_state(True, None)  # loading counts as "busy" so the button can show stop

        def fetch():
            try:
                path = self._gemini_wav(text, lang, accent, slow, gemini_model, gemini_voice)
            except TTSError as e:
                if gen != self._gen:
                    return
                if self.has_windows_voice(lang):  # e.g. quota exhausted: fall back to the Windows voice
                    logging.warning("Gemini TTS failed, using Windows voice: %s", e)
                    self._q.put(("sapi", gen, text, lang, accent, slow))
                else:
                    self.on_state(False, str(e))
                return
            if gen == self._gen:
                self._q.put(("wav", gen, path))

        threading.Thread(target=fetch, daemon=True).start()

    def stop(self):
        self._q.put(("stop", self._next_gen()))

    # ---------- worker thread (owns the SAPI COM object) ----------

    def _next_gen(self) -> int:
        with self._lock:
            self._gen += 1
            return self._gen

    def _loop(self):
        voice, tokens = None, []
        try:
            import comtypes
            import comtypes.client as cc
            comtypes.CoInitialize()
            voice = cc.CreateObject("SAPI.SpVoice", dynamic=True)
            tokens = self._load_tokens(cc, voice)
            self.win_langs = {lang for lang, _ in tokens}
        except Exception:
            logging.exception("Windows speech (SAPI) is not available")
        self._ready.set()

        sapi_busy, wav_until = False, 0.0
        playing_gen = 0  # which request is audible; "finished" is only reported for the newest one
        while True:
            try:
                cmd = self._q.get(timeout=0.08)
            except queue.Empty:
                cmd = None
            if cmd:
                kind = cmd[0]
                # anything new interrupts what is playing
                if sapi_busy:
                    voice.Speak("", 3)  # async + purge = stop
                    sapi_busy = False
                if wav_until:
                    winsound.PlaySound(None, 0)
                    wav_until = 0.0
                if kind == "stop":
                    if cmd[1] == self._gen:
                        self.on_state(False, None)
                elif kind == "halt":
                    pass  # only interrupts (done above), state stays "busy"
                elif kind == "sapi" and cmd[1] == self._gen:
                    _, _, text, lang, accent, slow = cmd
                    tok = self._pick_token(tokens, lang, accent)
                    if voice is None or tok is None:
                        self.on_state(False, "Suara Windows tidak tersedia.")
                        continue
                    try:
                        voice.Voice = tok
                        voice.Rate = WIN_SLOW_RATE if slow else 0
                        voice.Speak(text, 1)  # async
                        sapi_busy, playing_gen = True, cmd[1]
                        self.on_state(True, None)
                    except Exception as e:
                        logging.exception("SAPI speak failed")
                        self.on_state(False, f"Gagal memutar suara: {e}")
                elif kind == "wav" and cmd[1] == self._gen:
                    path = cmd[2]
                    try:
                        with wave.open(str(path)) as w:
                            secs = w.getnframes() / w.getframerate()
                        winsound.PlaySound(str(path), winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
                        wav_until, playing_gen = time.time() + secs + 0.1, cmd[1]
                        self.on_state(True, None)
                    except (OSError, RuntimeError, wave.Error) as e:
                        self.on_state(False, f"Gagal memutar audio: {e}")
            # detect natural end of playback
            if sapi_busy and voice.WaitUntilDone(0):
                sapi_busy = False
                if playing_gen == self._gen:
                    self.on_state(False, None)
            if wav_until and time.time() >= wav_until:
                wav_until = 0.0
                if playing_gen == self._gen:
                    self.on_state(False, None)

    @staticmethod
    def _load_tokens(cc, voice):
        """[(lang, token)] from OneCore voices (newer) first, then classic SAPI voices."""
        out = []
        for cat_id in (r"HKEY_LOCAL_MACHINE\SOFTWARE\Microsoft\Speech_OneCore\Voices", None):
            try:
                if cat_id:
                    cat = cc.CreateObject("SAPI.SpObjectTokenCategory", dynamic=True)
                    cat.SetId(cat_id, False)
                    coll = cat.EnumerateTokens()
                else:
                    coll = voice.GetVoices()
                for i in range(coll.Count):
                    tok = coll.Item(i)
                    lcid = (tok.GetAttribute("Language") or "").split(";")[0].lower()
                    if lcid in LCID:
                        out.append((LCID[lcid], tok))
            except Exception:
                logging.exception("Could not list voices for %s", cat_id or "SAPI")
        return out

    @staticmethod
    def _pick_token(tokens, lang, accent):
        if lang == "en":
            want = "en-gb" if accent == "uk" else "en-us"
            for code, tok in tokens:
                if code == want:
                    return tok
        for code, tok in tokens:
            if code.startswith(lang):
                return tok
        return None

    # ---------- Gemini ----------

    def _gemini_wav(self, text, lang, accent, slow, model, voice_name) -> Path:
        styles = []
        if slow:
            styles.append("speaking slowly and clearly")
        if lang == "en":
            styles.append("with a British English accent" if accent == "uk" else "with an American English accent")
        style = ", ".join(styles)
        key = hashlib.sha256("\x1f".join((model, voice_name, style, text)).encode()).hexdigest()[:32]
        path = self.cache_dir / f"{key}.wav"
        if path.exists():
            path.touch()  # mark as recently used
            return path

        item = {"type": "text", "text": text}
        if style:
            item["annotations"] = [{"type": "speech_metadata", "style": style}]
        body = json.dumps({
            "model": model,
            "input": [{"type": "user_input", "content": [item]}],
            "response_format": {"type": "audio"},
            "generation_config": {"speech_config": [{"voice": voice_name}]},
        })
        try:
            conn = http.client.HTTPSConnection(API_HOST, timeout=30, context=ssl.create_default_context())
            conn.request("POST", "/v1beta/interactions", body,
                         {"Content-Type": "application/json", "x-goog-api-key": self.api_key})
            resp = conn.getresponse()
            raw = resp.read()
            conn.close()
        except OSError as e:
            raise TTSError(f"Gagal terhubung ke Gemini TTS ({e}).") from e
        if resp.status != 200:
            try:
                msg = json.loads(raw)["error"]["message"]
            except (ValueError, KeyError, TypeError):
                msg = raw[:200].decode("utf-8", "replace")
            if resp.status == 429:
                raise TTSError("Kuota Gemini TTS habis. Coba lagi nanti.")
            raise TTSError(f"Gemini TTS error {resp.status}: {msg[:160]}")
        try:
            data = json.loads(raw)
            clips = [c for s in data.get("steps", []) if s.get("type") == "model_output"
                     for c in s.get("content", []) if c.get("type") == "audio"]
            audio = base64.b64decode(clips[-1]["data"])
        except (ValueError, KeyError, IndexError, TypeError) as e:
            raise TTSError("Respons Gemini TTS tidak berisi audio.") from e
        tmp = path.with_suffix(".tmp")
        tmp.write_bytes(audio)
        tmp.replace(path)
        self._trim_cache()
        return path

    def _trim_cache(self):
        files = sorted(self.cache_dir.glob("*.wav"), key=lambda p: p.stat().st_mtime, reverse=True)
        for old in files[CACHE_LIMIT:]:
            try:
                old.unlink()
            except OSError:
                pass
