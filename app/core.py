"""App logic, independent of the UI: runs AI jobs in threads and reports
progress through `on_event(dict)` (called from worker threads)."""
import logging
import threading
import time

import pyperclip

from . import llm, system, tts
from .config import AUDIO_CACHE_DIR, HISTORY_DB, Settings, load_api_key, save_api_key
from .history import History
from .langdetect import detect


class App:
    def __init__(self):
        self.settings = Settings()
        api_key = load_api_key()
        self.llm = llm.LLM(api_key)
        self.on_tts = lambda playing, error: None  # set by the UI
        self.speaker = tts.Speaker(api_key, AUDIO_CACHE_DIR, on_state=lambda p, e=None: self.on_tts(p, e))
        self.history = History(HISTORY_DB)
        self.hotkeys = system.Hotkeys()
        self.on_event = lambda e: None  # set by the UI
        self.on_hotkey = lambda tab, text: None  # set by the UI
        self._job = 0
        self._job_lock = threading.Lock()

    # ---------- hotkeys ----------

    def apply_hotkeys(self) -> list:
        return self.hotkeys.register({
            self.settings["hotkey_translate"]: lambda: self._from_selection("translate"),
            self.settings["hotkey_grammar"]: lambda: self._from_selection("grammar"),
        })

    def _from_selection(self, tab: str):
        logging.info("Hotkey pressed: %s", tab)
        text = ""
        try:
            text = system.grab_selection()
        except Exception:  # never let a clipboard problem stop the window from opening
            logging.exception("Could not read the selected text")
        logging.info("Selected text: %d chars", len(text))
        self.on_hotkey(tab, text)

    # ---------- pronunciation ----------

    def speak(self, text: str, lang: str):
        s = self.settings
        self.speaker.speak(text, lang, engine=s["tts_engine"], accent=s["tts_accent"], slow=s["tts_slow"],
                           gemini_model=s["tts_model"], gemini_voice=s["tts_voice"])

    def stop_speaking(self):
        self.speaker.stop()

    # ---------- settings ----------

    def save_settings(self, patch: dict) -> list:
        """Apply a settings change; returns error messages (if any)."""
        before = dict(self.settings.data)
        data = self.settings.update(patch)
        errors = []
        if (data["hotkey_translate"], data["hotkey_grammar"]) != (before["hotkey_translate"], before["hotkey_grammar"]):
            failed = self.apply_hotkeys()
            if failed:
                errors.append("Hotkey tidak valid atau sudah dipakai aplikasi lain: " + ", ".join(failed))
        if data["start_with_windows"] != before["start_with_windows"]:
            try:
                system.set_autostart(data["start_with_windows"])
            except OSError as e:
                errors.append(f"Gagal mengatur autostart: {e}")
        return errors

    def update_api_key(self, api_key: str):
        api_key = api_key.strip()
        save_api_key(api_key)
        self.llm.api_key = api_key
        self.speaker.api_key = api_key

    # ---------- jobs ----------

    def _new_job(self) -> int:
        with self._job_lock:
            self._job += 1
            return self._job

    def _alive(self, job: int) -> bool:
        return job == self._job

    def cancel(self):
        self._new_job()

    def models_for(self, kind: str) -> list:
        """Primary model first, the other configured model as automatic fallback."""
        primary = self.settings["grammar_model" if kind == "grammar" else "translate_model"]
        other = self.settings["translate_model" if kind == "grammar" else "grammar_model"]
        return [primary] if other == primary else [primary, other]

    def _run(self, job, kind, cache_key, source, models, system_prompt, user_prompt, display, finish):
        """Stream one AI request in a thread. Events: status, chunk, done, error."""
        emit = self.on_event

        def work():
            cached = self.history.lookup(cache_key)
            if cached:
                cached["cached"] = True
                self._auto_copy(cached)
                emit({"type": "done", "job": job, "kind": kind, "result": cached})
                return
            t0 = time.time()
            for n, model in enumerate(models):
                raw = ""
                try:
                    last = n + 1 == len(models)
                    timeout = llm.LAST_TRY_TIMEOUT if last else llm.READ_TIMEOUT
                    for piece in self.llm.stream(model, system_prompt, user_prompt, timeout=timeout):
                        if not self._alive(job):
                            return
                        raw += piece
                        emit({"type": "chunk", "job": job, "kind": kind, "text": display(raw)})
                    break
                except llm.LLMError as e:
                    if not self._alive(job):
                        return
                    if e.retryable and n + 1 < len(models):
                        emit({"type": "status", "job": job, "kind": kind,
                              "message": f"{model} sibuk, pindah ke {models[n + 1]}…"})
                        continue
                    emit({"type": "error", "job": job, "kind": kind, "message": str(e)})
                    return
            if not self._alive(job):
                return
            result = finish(raw)
            result["model"] = model
            result["seconds"] = round(time.time() - t0, 2)
            self.history.add(kind, cache_key, source, result)
            self._auto_copy(result)
            emit({"type": "done", "job": job, "kind": kind, "result": result})

        threading.Thread(target=work, daemon=True).start()

    def _auto_copy(self, result: dict):
        """'Auto-copy result' setting: put the translation / corrected text on the clipboard."""
        if not self.settings["auto_copy"]:
            return
        text = result.get("translation") or result.get("corrected") or ""
        if text:
            try:
                pyperclip.copy(text)
            except pyperclip.PyperclipException:
                logging.exception("Auto-copy failed")

    def translate(self, text: str, direction: str = "auto", tone: str = "formal"):
        text = (text or "").strip()
        if not text:
            return None
        src = detect(text) if direction == "auto" else direction.split("-")[0]
        tgt = "en" if src == "id" else "id"
        job = self._new_job()
        sys_p, user_p = llm.translate_prompt(text, src, tgt, tone)
        self._run(job, "translate", History.key("translate", src, tgt, tone, text), text, self.models_for("translate"),
                  sys_p, user_p, display=llm.clean,
                  finish=lambda raw: {"source": text, "translation": llm.clean(raw), "src": src, "tgt": tgt,
                                      "tone": tone})
        return {"job": job, "src": src, "tgt": tgt}

    def refine(self, text: str, draft: str, src: str, tgt: str, tone: str = "formal"):
        text, draft = (text or "").strip(), (draft or "").strip()
        if not text or not draft:
            return None
        job = self._new_job()
        sys_p, user_p = llm.refine_prompt(text, draft, src, tgt, tone)
        self._run(job, "translate", History.key("refine", src, tgt, tone, text, draft), text,
                  self.models_for("grammar"),  # the stronger model first
                  sys_p, user_p, display=llm.clean,
                  finish=lambda raw: {"source": text, "translation": llm.clean(raw), "src": src, "tgt": tgt,
                                      "tone": tone, "refined": True})
        return {"job": job, "src": src, "tgt": tgt}

    def grammar(self, text: str, mode: str = "quick"):
        text = (text or "").strip()
        if not text:
            return None
        mode = "detailed" if mode == "detailed" else "quick"
        lang = self.settings["explain_lang"]
        job = self._new_job()
        sys_p, user_p = llm.grammar_prompt(text, mode, lang)

        def finish(raw):
            if mode == "detailed":
                corrected, issues = llm.parse_grammar(raw)
            else:
                corrected, issues = llm.clean(raw), []
            return {"source": text, "corrected": corrected, "issues": issues, "mode": mode,
                    "diff": llm.word_diff(text, corrected), "changed": corrected != text}

        self._run(job, "grammar", History.key("grammar", mode, lang, text), text, self.models_for("grammar"),
                  sys_p, user_p, display=llm.grammar_display, finish=finish)
        return {"job": job}
