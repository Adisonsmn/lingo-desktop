"""CustomTkinter UI, styled after the Stitch design (tokens: indigo #5B5BD6,
neutral surfaces, 8–12 px radius, light & dark)."""
import ctypes
import gc
import queue
import time
import tkinter as tk
import tkinter.font as tkfont

import customtkinter as ctk
import pyperclip

from . import system
from .config import APP_NAME, ASSETS_DIR, MODEL_SUGGESTIONS
from .tts import GEMINI_VOICES
from .core import App
from .langdetect import detect

# ---------- design tokens (light, dark) ----------
C = {
    "surface": ("#F7F7F8", "#1C1C1E"),
    "card": ("#FFFFFF", "#2C2C2E"),
    "subtle": ("#EFEFF2", "#242426"),
    "text": ("#18181B", "#F5F5F7"),
    "muted": ("#68686E", "#A1A1A6"),
    "outline": ("#E5E5EA", "#38383A"),
    "primary": ("#5B5BD6", "#5B5BD6"),
    "primary_hover": ("#4E4EC4", "#6A6AE0"),
    "primary_cont": ("#F2EFFF", "#27274A"),
    "on_primary_cont": ("#1B119B", "#E2DFFF"),
    "error": ("#D92D20", "#FF6B5B"),
    "error_cont": ("#FFEDEA", "#411B1A"),
    "on_error_cont": ("#930002", "#FFB4A8"),
    "success": ("#15803D", "#5EBF74"),
    "success_cont": ("#DCFCE7", "#163822"),
    "on_success_cont": ("#003916", "#95F8A7"),
}
ICON = {
    "pin": "", "pinned": "", "history": "", "settings": "", "copy": "",
    "x": "", "swap": "", "back": "", "delete": "", "search": "",
    "check": "", "bolt": "", "read": "", "error": "", "logo": "",
    "chevron": "\uE70D", "volume": "\uE767", "stop": "\uE71A",
}
LANG = {"id": "Indonesian", "en": "English"}
TYPE_BADGE = {  # issue type -> (bg, fg)
    "Grammar": ("primary_cont", "on_primary_cont"),
    "Spelling": ("error_cont", "on_error_cont"),
}


def ago(ts: float) -> str:
    s = time.time() - ts
    if s < 60:
        return "just now"
    if s < 3600:
        return f"{int(s // 60)}m ago"
    if s < 86400:
        return f"{int(s // 3600)}h ago"
    return f"{int(s // 86400)}d ago"


def short(text: str, n: int) -> str:
    text = " ".join(text.split())
    return text if len(text) <= n else text[: n - 1].rstrip() + "…"


class UI:
    def __init__(self, app: App):
        self.app = app
        self.q: queue.Queue = queue.Queue()
        self.job = {"translate": 0, "grammar": 0}
        self.direction = "auto"
        self.tone = "formal"  # every launch starts formal
        self.last_tr = None
        self.last_gr = None
        self.tab = "translate"
        self.view = "translate"
        self.hist_kind = "all"
        self._recording = None
        self._mode_seen = None
        self._toast_after = None

        app.on_event = lambda e: self.q.put(("event", e))
        app.on_hotkey = lambda tab, text: self.q.put(("hotkey", tab, text))
        app.on_tts = lambda playing, error: self.q.put(("tts", playing, error))
        self._speak_btn = None

        self._debouncers = {}
        # We color the native title bar ourselves (_style_titlebar); CTk's own version
        # withdraws/re-shows the window on every theme change.
        ctk.CTk._deactivate_windows_window_header_manipulation = True
        ctk.set_appearance_mode(app.settings["theme"])
        self.root = root = ctk.CTk(fg_color=C["surface"])
        root.title(APP_NAME)
        root.geometry("440x640")
        root.minsize(380, 520)
        root.protocol("WM_DELETE_WINDOW", self.hide)
        root.attributes("-topmost", app.settings["always_on_top"])
        root.after(300, lambda: root.iconbitmap(str(ASSETS_DIR / "icon.ico")))

        fams = set(tkfont.families(root))
        base = "Segoe UI Variable Text" if "Segoe UI Variable Text" in fams else "Segoe UI"
        icon_fam = "Segoe Fluent Icons" if "Segoe Fluent Icons" in fams else "Segoe MDL2 Assets"
        self.f_body = ctk.CTkFont(base, 14)
        self.f_small = ctk.CTkFont(base, 13)
        self.f_label = ctk.CTkFont(base, 12, "normal")
        self.f_label_b = ctk.CTkFont(base, 12, "bold")
        self.f_title = ctk.CTkFont(base, 14, "bold")
        self.f_mono = ctk.CTkFont("Cascadia Mono" if "Cascadia Mono" in fams else "Consolas", 11)
        self.f_icon = ctk.CTkFont(icon_fam, 14)
        self.f_icon_s = ctk.CTkFont(icon_fam, 12)
        self.f_icon_l = ctk.CTkFont(icon_fam, 22)

        self._build()
        self._bind_keys()
        self.show_view("translate")
        root.after(30, self._poll)
        root.after(200, self._sync_theme_extras)

    # ================= building blocks =================

    def icon_btn(self, master, icon, cmd, size=28, small=False, color="muted"):
        return ctk.CTkButton(master, text=ICON[icon], font=self.f_icon_s if small else self.f_icon,
                             width=size, height=size, corner_radius=8, fg_color="transparent",
                             hover_color=C["subtle"], text_color=C[color], command=cmd)

    def card(self, master, **kw):
        return ctk.CTkFrame(master, fg_color=C["card"], corner_radius=12, border_width=1,
                            border_color=C["outline"], **kw)

    def circle(self, icon, size, bg, fg):
        """Round icon badge as an image (labels can't be perfect circles)."""
        from PIL import Image, ImageDraw, ImageFont
        imgs = []
        for i in (0, 1):
            s = size * 3
            im = Image.new("RGBA", (s, s), (0, 0, 0, 0))
            d = ImageDraw.Draw(im)
            d.ellipse((0, 0, s - 1, s - 1), fill=C[bg][i])
            try:
                font = ImageFont.truetype("SegoeIcons.ttf", int(s * 0.42))
            except OSError:
                font = ImageFont.truetype("segmdl2.ttf", int(s * 0.42))
            d.text((s / 2, s / 2), ICON[icon], font=font, fill=C[fg][i], anchor="mm")
            imgs.append(im.resize((size * 2, size * 2), Image.LANCZOS))
        return ctk.CTkImage(light_image=imgs[0], dark_image=imgs[1], size=(size, size))

    def chip(self, master, text, cmd, icon=None):
        b = ctk.CTkButton(master, text=(f"{ICON[icon]}  " if icon else "") + text, font=self.f_label,
                          height=26, corner_radius=13, border_width=1, command=cmd, width=0)
        b._lingo_icon = icon
        return b

    def set_chip(self, b, active):
        b.configure(fg_color=C["primary_cont"] if active else C["card"],
                    hover_color=C["primary_cont"] if active else C["subtle"],
                    text_color=C["on_primary_cont"] if active else C["muted"],
                    border_color=C["primary"] if active else C["outline"])

    def primary_btn(self, master, text, hint, cmd):
        return ctk.CTkButton(master, text=f"{text}    {hint}", font=self.f_label_b, height=38,
                             corner_radius=8, fg_color=C["primary"], hover_color=C["primary_hover"],
                             text_color="#FFFFFF", command=cmd)

    def textbox(self, master, height, readonly=False):
        t = ctk.CTkTextbox(master, height=height, fg_color="transparent", text_color=C["text"],
                           font=self.f_body, wrap="word", border_width=0, corner_radius=0,
                           border_spacing=0, activate_scrollbars=True)
        t.bind("<Control-a>", lambda e: (t._textbox.tag_add("sel", "1.0", "end"), "break")[1])
        if readonly:
            t.configure(state="disabled")
        return t

    def set_text(self, t, text, segments=None):
        t.configure(state="normal")
        t.delete("1.0", "end")
        if segments:
            for seg in segments:
                t.insert("end", seg["text"], () if seg["op"] == "eq" else (seg["op"],))
        elif text:
            t.insert("1.0", text)
        t.configure(state="disabled")

    def focus_border(self, textbox, card):
        textbox.bind("<FocusIn>", lambda e: card.configure(border_color=C["primary"]), add="+")
        textbox.bind("<FocusOut>", lambda e: card.configure(border_color=C["outline"]), add="+")

    def hline(self, master):
        return ctk.CTkFrame(master, height=1, fg_color=C["outline"], corner_radius=0)

    def banner(self, master, retry_cmd):
        f = ctk.CTkFrame(master, fg_color=C["error_cont"], corner_radius=8, border_width=1,
                         border_color=C["error"])
        ctk.CTkLabel(f, text=ICON["error"], font=self.f_icon, text_color=C["on_error_cont"]).pack(side="left", padx=(12, 6), pady=8)
        f.msg = ctk.CTkLabel(f, text="", font=self.f_label, text_color=C["on_error_cont"], justify="left",
                             anchor="w", wraplength=290)
        f.msg.pack(side="left", fill="x", expand=True, pady=8)
        ctk.CTkButton(f, text="Retry", font=self.f_label_b, width=50, height=24, fg_color="transparent",
                      hover_color=C["error_cont"], text_color=C["on_error_cont"], command=retry_cmd).pack(side="right", padx=6)
        return f

    # ================= layout =================

    def _build(self):
        root = self.root
        # bottom bar
        self.bottom = ctk.CTkFrame(root, height=40, fg_color=C["card"], corner_radius=0)
        self.bottom.pack(side="bottom", fill="x")
        self.hline(root).pack(side="bottom", fill="x")
        self.bottom_label = ctk.CTkLabel(self.bottom, text="", font=self.f_label, text_color=C["muted"])
        self.bottom_label.pack(side="left", padx=16)
        self.btn_settings = self.icon_btn(self.bottom, "settings", lambda: self.show_view("settings"))
        self.btn_settings.pack(side="right", padx=(2, 10), pady=6)
        self.btn_history = self.icon_btn(self.bottom, "history", lambda: self.show_view("history"))
        self.btn_history.pack(side="right", padx=2)
        self.btn_pin = self.icon_btn(self.bottom, "pin", self.toggle_pin)
        self.btn_pin.pack(side="right", padx=2)
        self.btn_speed = ctk.CTkButton(self.bottom, text="1×", font=self.f_label_b, width=44, height=28,
                                       corner_radius=8, fg_color="transparent", hover_color=C["subtle"],
                                       text_color=C["muted"], command=self.toggle_speed)
        self.btn_speed.pack(side="right", padx=2)

        # body
        self.body = ctk.CTkFrame(root, fg_color="transparent")
        self.body.pack(side="top", fill="both", expand=True, padx=16, pady=(14, 12))

        # tabs (shared by translate & grammar)
        self.tabs = ctk.CTkSegmentedButton(
            self.body, values=["Translate", "Grammar"], command=lambda v: self.show_view(v.lower()),
            font=self.f_title, height=34, corner_radius=8, fg_color=C["subtle"], selected_color=C["card"],
            selected_hover_color=C["card"], unselected_color=C["subtle"], unselected_hover_color=C["subtle"],
            text_color=C["text"])

        self.views = {
            "translate": self._build_translate(),
            "grammar": self._build_grammar(),
            "history": self._build_history(),
            "settings": self._build_settings(),
        }

        self.toast_lbl = ctk.CTkLabel(root, text="", font=self.f_label_b, fg_color=C["text"],
                                      text_color=C["card"], corner_radius=14, height=28)

    # ---------- translate ----------
    def _build_translate(self):
        v = ctk.CTkFrame(self.body, fg_color="transparent")

        bar = ctk.CTkFrame(v, fg_color="transparent")
        bar.pack(fill="x", pady=(0, 2))
        pill = dict(font=self.f_label_b, height=30, corner_radius=15, fg_color=C["card"], hover_color=C["subtle"],
                    border_width=1, border_color=C["outline"], text_color=C["text"])
        self.src_pill = ctk.CTkButton(bar, text="Auto-detect", command=self.cycle_direction, **pill)
        self.src_pill.pack(side="left", fill="x", expand=True)
        self.icon_btn(bar, "swap", self.swap, size=32).pack(side="left", padx=6)
        self.tgt_pill = ctk.CTkButton(bar, text="English", command=self.swap, **pill)
        self.tgt_pill.pack(side="left", fill="x", expand=True)
        sub = ctk.CTkFrame(v, fg_color="transparent")
        sub.pack(fill="x", pady=(6, 8))
        self.detected_lbl = ctk.CTkLabel(sub, text="", font=self.f_label, text_color=C["muted"], anchor="w")
        self.detected_lbl.pack(side="left", padx=4)
        self.seg_tone = ctk.CTkSegmentedButton(
            sub, values=["Formal", "Informal"], command=self.set_tone, font=self.f_label, height=26,
            corner_radius=8, fg_color=C["subtle"], selected_color=C["card"],
            selected_hover_color=C["card"], unselected_color=C["subtle"],
            unselected_hover_color=C["outline"], text_color=C["text"])
        self.seg_tone.set("Formal")
        self.seg_tone.pack(side="right")

        inc = self.card(v)
        inc.pack(fill="x")
        self.tr_in = self.textbox(inc, 104)
        self.tr_in.pack(fill="x", padx=12, pady=(10, 0))
        foot = ctk.CTkFrame(inc, fg_color="transparent", height=28)
        foot.pack(fill="x", padx=(12, 6), pady=(0, 6))
        self.tr_count = ctk.CTkLabel(foot, text="0", font=self.f_label, text_color=C["muted"])
        self.icon_btn(foot, "x", lambda: self.clear(self.tr_in), size=24, small=True).pack(side="right")
        self.tr_count.pack(side="right", padx=6)
        self.speak_btn(foot, self._speech_tr_in).pack(side="left")
        self.focus_border(self.tr_in, inc)
        self.tr_in.bind("<KeyRelease>", lambda e: self._on_tr_input(), add="+")

        self.tr_card = outc = self.card(v)
        outc.pack(fill="both", expand=True, pady=(12, 0))
        self.tr_prog = ctk.CTkProgressBar(outc, mode="indeterminate", height=2, corner_radius=0,
                                          progress_color=C["card"], fg_color=C["card"])
        self.tr_prog.pack(fill="x", padx=12, pady=(1, 0))
        self.tr_out = self.textbox(outc, 90, readonly=True)
        self.tr_out.pack(fill="both", expand=True, padx=12, pady=(6, 0))
        self.hline(outc).pack(fill="x", padx=12)
        foot = ctk.CTkFrame(outc, fg_color="transparent")
        foot.pack(fill="x", padx=8, pady=6)
        self.btn_refine = ctk.CTkButton(foot, text="✦  Refine with AI", font=self.f_label, height=28, width=0,
                                        corner_radius=8, fg_color=C["subtle"], hover_color=C["outline"],
                                        border_width=1, border_color=C["outline"], text_color=C["text"],
                                        command=self.refine)
        self.btn_refine.pack(side="left")
        ctk.CTkButton(foot, text=f"{ICON['copy']}", font=self.f_icon_s, width=28, height=28, corner_radius=8,
                      fg_color="transparent", hover_color=C["subtle"], text_color=C["muted"],
                      command=lambda: self.copy(self.last_tr and self.last_tr["translation"])).pack(side="right")
        self.speak_btn(foot, self._speech_tr_out, size=28).pack(side="right")
        self.tr_meta = ctk.CTkLabel(foot, text="", font=self.f_label, text_color=C["muted"])
        self.tr_meta.pack(side="right", padx=6)

        self.tr_err = self.banner(v, self.run_translate)
        self.btn_translate = self.primary_btn(v, "Translate", "Ctrl + Enter", self.run_translate)
        self.btn_translate.pack(fill="x", pady=(12, 0))
        return v

    # ---------- grammar ----------
    def _build_grammar(self):
        v = ctk.CTkFrame(self.body, fg_color="transparent")

        chips = ctk.CTkFrame(v, fg_color="transparent")
        chips.pack(fill="x", pady=(0, 10))
        self.chip_quick = self.chip(chips, "Quick", lambda: self.set_mode("quick"), "bolt")
        self.chip_quick.pack(side="left")
        self.chip_detail = self.chip(chips, "Detailed", lambda: self.set_mode("detailed"), "read")
        self.chip_detail.pack(side="left", padx=8)

        inc = self.card(v)
        inc.pack(fill="x")
        self.gr_in = self.textbox(inc, 76)
        self.gr_in.pack(fill="x", padx=12, pady=(10, 0))
        foot = ctk.CTkFrame(inc, fg_color="transparent", height=28)
        foot.pack(fill="x", padx=(12, 6), pady=(0, 6))
        self.gr_hint = ctk.CTkLabel(foot, text="", font=self.f_label, text_color=C["error"], cursor="hand2")
        self.gr_hint.pack(side="left")
        self.gr_hint.bind("<Button-1>", lambda e: self.grammar_to_translate())
        self.icon_btn(foot, "x", lambda: self.clear(self.gr_in), size=24, small=True).pack(side="right")
        self.gr_count = ctk.CTkLabel(foot, text="0", font=self.f_label, text_color=C["muted"])
        self.gr_count.pack(side="right", padx=6)
        self.focus_border(self.gr_in, inc)
        self.gr_in.bind("<KeyRelease>", lambda e: self._on_gr_input(), add="+")

        self.btn_check = self.primary_btn(v, "Check", "Ctrl + Enter", self.run_grammar)
        self.btn_check.pack(fill="x", pady=(10, 0))

        self.gr_card = outc = self.card(v)
        outc.pack(fill="x", pady=(12, 0))
        self.gr_prog = ctk.CTkProgressBar(outc, mode="indeterminate", height=2, corner_radius=0,
                                          progress_color=C["card"], fg_color=C["card"])
        self.gr_prog.pack(fill="x", padx=12, pady=(1, 0))
        head = ctk.CTkFrame(outc, fg_color="transparent")
        head.pack(fill="x", padx=(14, 6), pady=(4, 0))
        ctk.CTkLabel(head, text="CORRECTED", font=self.f_label_b, text_color=C["muted"]).pack(side="left")
        ctk.CTkButton(head, text=f"{ICON['copy']}  Copy corrected", font=self.f_label, width=0, height=26,
                      corner_radius=8, fg_color="transparent", hover_color=C["primary_cont"],
                      text_color=C["primary"],
                      command=lambda: self.copy(self.last_gr and self.last_gr["corrected"])).pack(side="right")
        self.speak_btn(head, self._speech_gr_out).pack(side="right")
        self.gr_out = self.textbox(outc, 70, readonly=True)
        self.gr_out.pack(fill="x", padx=12, pady=(2, 0))
        self.gr_meta = ctk.CTkLabel(outc, text="", font=self.f_label, text_color=C["muted"], height=20, anchor="w")
        self.gr_meta.pack(fill="x", padx=14, pady=(0, 6))

        self.gr_err = self.banner(v, self.run_grammar)

        self.gr_success = ctk.CTkFrame(v, fg_color=C["success_cont"], corner_radius=12, border_width=1,
                                       border_color=C["success"])
        ctk.CTkLabel(self.gr_success, text="", image=self.circle("check", 34, "success", "card")
                     ).pack(side="left", padx=14, pady=12)
        box = ctk.CTkFrame(self.gr_success, fg_color="transparent")
        box.pack(side="left", fill="x")
        ctk.CTkLabel(box, text="Looks good! No issues found.", font=self.f_title,
                     text_color=C["on_success_cont"], anchor="w").pack(fill="x")
        ctk.CTkLabel(box, text="Grammar, spelling, and phrasing read naturally.", font=self.f_label,
                     text_color=C["on_success_cont"], anchor="w").pack(fill="x")

        self.gr_issues = ctk.CTkScrollableFrame(v, fg_color="transparent", corner_radius=0,
                                                scrollbar_button_color=C["outline"])
        return v

    # ---------- history ----------
    def _build_history(self):
        v = ctk.CTkFrame(self.body, fg_color="transparent")
        head = ctk.CTkFrame(v, fg_color="transparent")
        head.pack(fill="x", pady=(0, 10))
        self.icon_btn(head, "back", self.back).pack(side="left")
        ctk.CTkLabel(head, text="History", font=self.f_title, text_color=C["text"]).pack(side="left", padx=6)
        self.btn_clear_hist = ctk.CTkButton(head, text="Clear all", font=self.f_label, width=0, height=26,
                                            corner_radius=8, fg_color="transparent", hover_color=C["error_cont"],
                                            text_color=C["error"], command=self.clear_history)
        self.btn_clear_hist.pack(side="right")

        self.hist_search = ctk.CTkEntry(v, placeholder_text="Search history…", font=self.f_small, height=34,
                                        corner_radius=10, border_width=1, border_color=C["outline"],
                                        fg_color=C["card"], text_color=C["text"],
                                        placeholder_text_color=C["muted"])
        self.hist_search.pack(fill="x")
        self.hist_search.bind("<KeyRelease>", lambda e: self._debounce("hist", 200, self.load_history))

        chips = ctk.CTkFrame(v, fg_color="transparent")
        chips.pack(fill="x", pady=10)
        self.hist_chips = {}
        for kind, label in (("all", "All"), ("translate", "Translate"), ("grammar", "Grammar")):
            b = self.chip(chips, label, lambda k=kind: self.set_hist_kind(k))
            b.pack(side="left", padx=(0, 8))
            self.hist_chips[kind] = b

        self.hist_list = ctk.CTkScrollableFrame(v, fg_color="transparent", corner_radius=0,
                                                scrollbar_button_color=C["outline"])
        self.hist_list.pack(fill="both", expand=True)
        return v

    # ---------- settings ----------
    def _build_settings(self):
        v = ctk.CTkFrame(self.body, fg_color="transparent")
        head = ctk.CTkFrame(v, fg_color="transparent")
        head.pack(fill="x", pady=(0, 6))
        self.icon_btn(head, "back", self.back).pack(side="left")
        ctk.CTkLabel(head, text="Settings", font=self.f_title, text_color=C["text"]).pack(side="left", padx=6)

        sc = ctk.CTkScrollableFrame(v, fg_color="transparent", corner_radius=0, scrollbar_button_color=C["outline"])
        sc.pack(fill="both", expand=True)
        s = self.app.settings

        def section(title):
            ctk.CTkLabel(sc, text=title, font=self.f_label_b, text_color=C["muted"], anchor="w").pack(fill="x", padx=4, pady=(8, 4))
            c = self.card(sc)
            c.pack(fill="x", padx=(0, 4))
            c._rows = 0
            return c

        def row(c, label):
            if c._rows:
                self.hline(c).pack(fill="x", padx=12)
            c._rows += 1
            r = ctk.CTkFrame(c, fg_color="transparent", height=44)
            r.pack(fill="x", padx=12, pady=6)
            ctk.CTkLabel(r, text=label, font=self.f_body, text_color=C["text"]).pack(side="left")
            return r

        combo = dict(values=MODEL_SUGGESTIONS, width=190, height=30, font=self.f_label, corner_radius=8,
                     fg_color=C["subtle"], border_color=C["outline"], button_color=C["outline"],
                     button_hover_color=C["muted"], text_color=C["text"], dropdown_fg_color=C["card"],
                     dropdown_text_color=C["text"], dropdown_hover_color=C["subtle"], dropdown_font=self.f_label)
        c = section("Models")
        self.combo_tr = ctk.CTkComboBox(row(c, "Translate model"), **combo,
                                        command=lambda v: self.save({"translate_model": v}))
        self.combo_tr.pack(side="right")
        self.combo_gr = ctk.CTkComboBox(row(c, "Grammar model"), **combo,
                                        command=lambda v: self.save({"grammar_model": v}))
        self.combo_gr.pack(side="right")
        for cb, key in ((self.combo_tr, "translate_model"), (self.combo_gr, "grammar_model")):
            cb.set(s[key])
            cb._entry.bind("<Return>", lambda e, cb=cb, k=key: self.save({k: cb.get()}))
            cb._entry.bind("<FocusOut>", lambda e, cb=cb, k=key: cb.get() != self.app.settings[k] and self.save({k: cb.get()}))

        c = section("Shortcut")
        hk = dict(width=150, height=30, font=self.f_mono, corner_radius=8, fg_color=C["subtle"],
                  hover_color=C["outline"], border_width=1, border_color=C["outline"], text_color=C["text"])
        self.hk_btns = {}
        for key, label in (("hotkey_translate", "Translate"), ("hotkey_grammar", "Grammar check")):
            b = ctk.CTkButton(row(c, label), text="", **hk)
            b.configure(command=lambda k=key: self.record_hotkey(k))
            b.pack(side="right")
            self.hk_btns[key] = b

        c = section("Appearance")
        segd = dict(font=self.f_label, height=28, corner_radius=8, fg_color=C["subtle"], selected_color=C["card"],
                    selected_hover_color=C["card"], unselected_color=C["subtle"],
                    unselected_hover_color=C["outline"], text_color=C["text"])
        self.seg_theme = ctk.CTkSegmentedButton(row(c, "Theme"), values=["Light", "Dark", "System"],
                                                command=lambda v: self.save({"theme": v.lower()}), **segd)
        self.seg_theme.pack(side="right")
        self.seg_lang = ctk.CTkSegmentedButton(row(c, "Explanations"), values=["Indonesia", "English"],
                                               command=lambda v: self.save({"explain_lang": "id" if v == "Indonesia" else "en"}),
                                               **segd)
        self.seg_lang.pack(side="right")

        c = section("General")
        self.switches = {}
        for key, label in (("start_with_windows", "Start with Windows"), ("always_on_top", "Always on top"),
                           ("auto_copy", "Auto-copy result")):
            sw = ctk.CTkSwitch(row(c, label), text="", width=52, switch_width=36, switch_height=20,
                               progress_color=C["primary"], fg_color=("#E5E5EA", "#3A3A3C"),
                               command=lambda k=key: self._switch_changed(k))
            sw.pack(side="right")
            self.switches[key] = sw

        c = section("Pronunciation")
        self.seg_engine = ctk.CTkSegmentedButton(
            row(c, "Voice"), values=["Windows", "Gemini"], **segd,
            command=lambda v: self.save({"tts_engine": v.lower()}))
        self.seg_engine.pack(side="right")
        self.seg_accent = ctk.CTkSegmentedButton(
            row(c, "English accent"), values=["US", "UK"], **segd,
            command=lambda v: self.save({"tts_accent": v.lower()}))
        self.seg_accent.pack(side="right")
        self.combo_voice = ctk.CTkComboBox(row(c, "Gemini voice"), **dict(combo, values=GEMINI_VOICES, width=150),
                                           command=lambda v: self.save({"tts_voice": v}))
        self.combo_voice.pack(side="right")
        has_id = self.app.speaker.has_windows_voice("id")
        ctk.CTkLabel(c, text=("Windows voice for Indonesian: installed" if has_id else
                              "No Indonesian Windows voice installed: Indonesian text uses Gemini.\n"
                              "Add one in Windows Settings → Time & language → Speech."),
                     font=self.f_label, text_color=C["muted"], justify="left", anchor="w").pack(fill="x", padx=12, pady=(0, 8))

        c = section("API")
        r = row(c, "API status")
        ok = self.app.llm.ready
        self.api_status_label = ctk.CTkLabel(
            r, text=("Connected (.env)" if ok else "Key missing"), font=self.f_label_b,
            text_color=C["success" if ok else "error"],
        )
        self.api_status_label.pack(side="right")
        self.api_status_dot = ctk.CTkLabel(
            r, text="●", font=self.f_small, text_color=C["success" if ok else "error"],
        )
        self.api_status_dot.pack(side="right", padx=4)

        r = row(c, "API key")
        self._api_key_visible = False
        self.api_key_entry = ctk.CTkEntry(
            r, width=150, height=30, font=self.f_mono, corner_radius=8, show="*",
            fg_color=C["subtle"], border_color=C["outline"], text_color=C["text"],
            placeholder_text="Enter API key", placeholder_text_color=C["muted"],
        )
        if self.app.llm.api_key:
            self.api_key_entry.insert(0, self.app.llm.api_key)
        self.api_key_entry.pack(side="right", padx=(6, 0))
        self.api_key_toggle = ctk.CTkButton(
            r, text="Show", font=self.f_label, width=48, height=28, corner_radius=8,
            fg_color=C["subtle"], hover_color=C["outline"], text_color=C["text"],
            command=self._toggle_api_key_visibility,
        )
        self.api_key_toggle.pack(side="right")
        ctk.CTkButton(
            r, text="Save", font=self.f_label, width=48, height=28, corner_radius=8,
            fg_color=C["primary"], hover_color=C["primary_hover"], text_color="white",
            command=self._save_api_key,
        ).pack(side="right")

        ctk.CTkButton(sc, text="Quit Lingo", font=self.f_label, width=0, height=28, corner_radius=8,
                      fg_color="transparent", hover_color=C["error_cont"], text_color=C["error"],
                      command=self.quit).pack(pady=12)
        return v

    def _toggle_api_key_visibility(self):
        self._api_key_visible = not self._api_key_visible
        self.api_key_entry.configure(show="" if self._api_key_visible else "*")
        self.api_key_toggle.configure(text="Hide" if self._api_key_visible else "Show")

    def _save_api_key(self):
        api_key = self.api_key_entry.get().strip()
        if not api_key:
            self.toast("Enter an API key first.")
            return
        try:
            self.app.update_api_key(api_key)
        except (OSError, ValueError) as e:
            self.toast(f"Could not save API key: {e}", 4000)
            return

        self.api_key_entry.delete(0, "end")
        self.api_key_entry.insert(0, api_key)
        self._api_key_visible = False
        self.api_key_entry.configure(show="*")
        self.api_key_toggle.configure(text="Show")
        self.api_status_label.configure(text="Connected (.env)", text_color=C["success"])
        self.api_status_dot.configure(text_color=C["success"])
        self.toast("API key saved and applied.")

    # ================= navigation & state =================

    def show_view(self, name):
        if self.view == "history" and name != "history":
            for w in self.hist_list.winfo_children():  # free the rows when leaving
                w.destroy()
        for v in self.views.values():
            v.pack_forget()
        is_tab = name in ("translate", "grammar")
        if is_tab:
            self.tab = name
            self.tabs.set(name.capitalize())
            self.tabs.pack(fill="x", pady=(0, 12))
        else:
            self.tabs.pack_forget()
        self.views[name].pack(fill="both", expand=True)
        self.view = name
        active = {"history": self.btn_history, "settings": self.btn_settings}
        for key, b in active.items():
            on = key == name
            b.configure(fg_color=C["primary_cont"] if on else "transparent",
                        text_color=C["primary"] if on else C["muted"])
        if name == "translate":
            self.tr_in.focus_set()
        elif name == "grammar":
            self.gr_in.focus_set()
        elif name == "history":
            self.set_hist_kind(self.hist_kind)
        elif name == "settings":
            self.render_settings()
        self.render_static()

    def back(self):
        self.show_view(self.tab)

    def render_static(self):
        s = self.app.settings
        pinned = s["always_on_top"]
        self.btn_pin.configure(text=ICON["pinned" if pinned else "pin"],
                               fg_color=C["primary_cont"] if pinned else "transparent",
                               text_color=C["primary"] if pinned else C["muted"])
        fmt = lambda h: " + ".join(k.capitalize() for k in h.split("+"))
        if self.view == "translate":
            self.bottom_label.configure(text=fmt(s["hotkey_translate"]))
        elif self.view == "grammar":
            self.bottom_label.configure(text=fmt(s["hotkey_grammar"]))
        elif self.view == "settings":
            self.bottom_label.configure(text="Lingo v1.0")
        self.set_chip(self.chip_quick, s["grammar_mode"] == "quick")
        self.set_chip(self.chip_detail, s["grammar_mode"] == "detailed")
        slow = s["tts_slow"]
        self.btn_speed.configure(text="0.75×" if slow else "1×",
                                 fg_color=C["primary_cont"] if slow else "transparent",
                                 text_color=C["primary"] if slow else C["muted"])

    def render_settings(self):
        s = self.app.settings
        self.combo_tr.set(s["translate_model"])
        self.combo_gr.set(s["grammar_model"])
        fmt = lambda h: " + ".join(k.capitalize() for k in h.split("+"))
        for k, b in self.hk_btns.items():
            b.configure(text=fmt(s[k]), border_color=C["outline"])
        self.seg_theme.set(s["theme"].capitalize())
        self.seg_engine.set(s["tts_engine"].capitalize())
        self.seg_accent.set(s["tts_accent"].upper())
        self.combo_voice.set(s["tts_voice"])
        self.seg_lang.set("Indonesia" if s["explain_lang"] == "id" else "English")
        for k, sw in self.switches.items():
            sw.select() if s[k] else sw.deselect()
            self._style_switch(sw)

    def _style_switch(self, sw):
        # Stitch style: grey knob when off, white knob when on.
        knob = "#FFFFFF" if sw.get() else C["muted"]
        sw.configure(button_color=knob, button_hover_color=knob)

    def _switch_changed(self, key):
        self._style_switch(self.switches[key])
        self.save({key: bool(self.switches[key].get())})

    def save(self, patch):
        for e in self.app.save_settings(patch):
            self.toast(e, 4000)
        if "theme" in patch:
            ctk.set_appearance_mode(self.app.settings["theme"])
            self.root.after(50, self._sync_theme_extras)
        if "always_on_top" in patch:
            self.root.attributes("-topmost", self.app.settings["always_on_top"])
        self.render_static()

    def toggle_pin(self):
        on = not self.app.settings["always_on_top"]
        self.save({"always_on_top": on})
        if self.view == "settings":
            self.render_settings()
        self.toast("Always on top: on" if on else "Always on top: off")

    # ================= translate =================

    def pair(self, detected=None):
        if self.direction == "auto":
            src = detected or "id"
            return src, ("en" if src == "id" else "id")
        src, tgt = self.direction.split("-")
        return src, tgt

    def render_langbar(self, detected=None):
        src, tgt = self.pair(detected)
        self.src_pill.configure(text="Auto-detect  ▾" if self.direction == "auto" else LANG[src])
        self.tgt_pill.configure(text=LANG[tgt])
        self.detected_lbl.configure(
            text=f"Detected: {LANG[detected]}" if self.direction == "auto" and detected else "")

    def _on_tr_input(self):
        text = self.tr_in.get("1.0", "end-1c")
        self.tr_count.configure(text=str(len(text)))
        self._debounce("detect", 250, lambda: self.render_langbar(detect(text) if text.strip() else None))

    def cycle_direction(self):
        order = ["auto", "id-en", "en-id"]
        self.direction = order[(order.index(self.direction) + 1) % len(order)]
        self._on_tr_input()

    def swap(self):
        t = self.last_tr
        cur = self.tr_in.get("1.0", "end-1c").strip()
        if t and cur == t["source"]:
            self.tr_in.delete("1.0", "end")
            self.tr_in.insert("1.0", t["translation"])
            self.direction = f"{t['tgt']}-{t['src']}"
            self.set_text(self.tr_out, t["source"])
            self.last_tr = {"source": t["translation"], "translation": t["source"], "src": t["tgt"], "tgt": t["src"]}
        else:
            src, tgt = self.pair(detect(cur) if cur else None)
            self.direction = f"{tgt}-{src}"
        self._on_tr_input()

    def _start(self, kind):
        prog, out, meta, err = ((self.tr_prog, self.tr_out, self.tr_meta, self.tr_err) if kind == "translate"
                                else (self.gr_prog, self.gr_out, self.gr_meta, self.gr_err))
        err.pack_forget()
        self.set_text(out, "")
        meta.configure(text="")
        prog.configure(progress_color=C["primary"])
        prog.start()

    def _stop(self, kind):
        prog = self.tr_prog if kind == "translate" else self.gr_prog
        prog.stop()
        prog.configure(progress_color=C["card"])

    def run_translate(self):
        text = self.tr_in.get("1.0", "end-1c").strip()
        if not text:
            return self.tr_in.focus_set()
        self._start("translate")
        r = self.app.translate(text, self.direction, self.tone)
        self.job["translate"] = r["job"]
        self.render_langbar(r["src"])

    def refine(self):
        t = self.last_tr
        if not t:
            return self.toast("Translate first, then refine")
        self._start("translate")
        r = self.app.refine(t["source"], t["translation"], t["src"], t["tgt"], self.tone)
        if r:
            self.job["translate"] = r["job"]

    def set_tone(self, value):
        self.tone = value.lower()
        # Re-translate the current text right away in the new tone (instant if done before).
        t = self.last_tr
        if t and self.tr_in.get("1.0", "end-1c").strip() == t["source"] and t.get("tone", "formal") != self.tone:
            self.run_translate()

    def show_translate(self, r):
        self._stop("translate")
        self.last_tr = r
        self.set_text(self.tr_out, r["translation"])
        self.tr_meta.configure(text=self.meta(r))
        self.btn_refine.configure(state="disabled" if r.get("refined") else "normal")

    @staticmethod
    def meta(r):
        if r.get("cached"):
            return "from history · instant"
        return " · ".join(x for x in (r.get("tone"), "refined" if r.get("refined") else None,
                                      r.get("model"), f"{r['seconds']}s" if r.get("seconds") is not None else None) if x)

    # ================= grammar =================

    def set_mode(self, mode):
        self.save({"grammar_mode": mode})

    def _on_gr_input(self):
        text = self.gr_in.get("1.0", "end-1c")
        self.gr_count.configure(text=str(len(text)))
        self._debounce("grhint", 300, lambda: self.gr_hint.configure(
            text="Looks Indonesian → Translate?" if len(text.strip()) > 8 and detect(text) == "id" else ""))

    def grammar_to_translate(self):
        text = self.gr_in.get("1.0", "end-1c")
        self.show_view("translate")
        self.tr_in.delete("1.0", "end")
        self.tr_in.insert("1.0", text)
        self._on_tr_input()

    def run_grammar(self):
        text = self.gr_in.get("1.0", "end-1c").strip()
        if not text:
            return self.gr_in.focus_set()
        self.gr_success.pack_forget()
        self._clear_issues()
        self._start("grammar")
        r = self.app.grammar(text, self.app.settings["grammar_mode"])
        self.job["grammar"] = r["job"]

    def _clear_issues(self):
        for w in self.gr_issues.winfo_children():
            w.destroy()
        self.gr_issues.pack_forget()

    def show_grammar(self, r):
        self._stop("grammar")
        self.last_gr = r
        self.set_text(self.gr_out, None, r["diff"])
        self.gr_meta.configure(text=self.meta(r))
        self._clear_issues()
        self.gr_success.pack_forget()
        if not r["changed"] and not r["issues"]:
            self.gr_success.pack(fill="x", pady=(12, 0))
            return
        if not r["issues"]:
            return
        self.gr_issues.pack(fill="both", expand=True, pady=(8, 0))
        for i in r["issues"]:
            c = ctk.CTkFrame(self.gr_issues, fg_color=C["card"], corner_radius=10, border_width=1,
                             border_color=C["outline"])
            c.pack(fill="x", pady=(0, 8), padx=(0, 4))
            top = ctk.CTkFrame(c, fg_color="transparent")
            top.pack(fill="x", padx=10, pady=(8, 2))
            bg, fg = TYPE_BADGE.get(i["type"], ("subtle", "muted"))
            ctk.CTkLabel(top, text=f"  {i['type']}  ", font=self.f_label, fg_color=C[bg], text_color=C[fg],
                         corner_radius=10, height=20).pack(side="right")
            if i["right"]:
                self.speak_btn(top, lambda i=i: (i["right"], "en"), size=22).pack(side="right", padx=(0, 4))
            ctk.CTkLabel(top, text=f"{i['wrong'] or '∅'}  →  {i['right'] or '∅'}", font=self.f_label_b,
                         text_color=C["text"], anchor="w", justify="left", wraplength=250).pack(side="left", fill="x")
            if i["explanation"]:
                ctk.CTkLabel(c, text=i["explanation"], font=self.f_small, text_color=C["muted"], anchor="w",
                             justify="left", wraplength=360).pack(fill="x", padx=10, pady=(0, 8))

    # ================= history =================

    def set_hist_kind(self, kind):
        self.hist_kind = kind
        for k, b in self.hist_chips.items():
            self.set_chip(b, k == kind)
        self.load_history()

    def load_history(self):
        for w in self.hist_list.winfo_children():
            w.destroy()
        items = self.app.history.list(self.hist_search.get().strip(), self.hist_kind, limit=60)
        self.bottom_label.configure(text=f"{len(items)} item{'s' if len(items) != 1 else ''}")
        if not items:
            box = ctk.CTkFrame(self.hist_list, fg_color="transparent")
            box.pack(fill="x", pady=60)
            searching = bool(self.hist_search.get().strip())
            ctk.CTkLabel(box, text="", image=self.circle("search" if searching else "history", 56, "card", "muted")).pack()
            if searching:
                ctk.CTkLabel(box, text="No results", font=self.f_title, text_color=C["text"]).pack(pady=(10, 2))
                return
            ctk.CTkLabel(box, text="No history yet", font=self.f_title, text_color=C["text"]).pack(pady=(10, 2))
            ctk.CTkLabel(box, text="Your recent translations and grammar checks\nwill appear here automatically.",
                         font=self.f_small, text_color=C["muted"]).pack()
            return
        for it in items:
            self._hist_row(it)

    def _hist_row(self, it):
        r = it["result"]
        result_text = r.get("translation") or r.get("corrected") or ""
        row = ctk.CTkFrame(self.hist_list, fg_color=C["card"], corner_radius=10, border_width=1,
                           border_color=C["outline"], cursor="hand2")
        row.pack(fill="x", pady=(0, 8), padx=(0, 4))
        top = ctk.CTkFrame(row, fg_color="transparent")
        top.pack(fill="x", padx=12, pady=(8, 0))
        ctk.CTkButton(top, text=ICON["delete"], font=self.f_icon_s, width=24, height=24, corner_radius=6,
                      fg_color="transparent", hover_color=C["error_cont"], text_color=C["muted"],
                      command=lambda: (self.app.history.delete(it["id"]), self.load_history())).pack(side="right")
        ctk.CTkButton(top, text=ICON["copy"], font=self.f_icon_s, width=24, height=24, corner_radius=6,
                      fg_color="transparent", hover_color=C["subtle"], text_color=C["muted"],
                      command=lambda: self.copy(result_text)).pack(side="right")
        src = ctk.CTkLabel(top, text=short(it["source"], 40), font=self.f_title, text_color=C["text"], anchor="w")
        src.pack(side="left", fill="x", expand=True)
        res = ctk.CTkLabel(row, text=short(result_text, 56), font=self.f_small, text_color=C["muted"], anchor="w")
        res.pack(fill="x", padx=12)
        bot = ctk.CTkFrame(row, fg_color="transparent")
        bot.pack(fill="x", padx=12, pady=(4, 8))
        is_tr = it["kind"] == "translate"
        badge = f"{r.get('src', '').upper()} → {r.get('tgt', '').upper()}" if is_tr else "Grammar"
        if is_tr and r.get("tone") == "informal":
            badge += " · Informal"
        ctk.CTkLabel(bot, text=f"  {badge}  ", font=self.f_label, height=20, corner_radius=10,
                     fg_color=C["primary_cont" if is_tr else "success_cont"],
                     text_color=C["on_primary_cont" if is_tr else "on_success_cont"]).pack(side="left")
        ctk.CTkLabel(bot, text=ago(it["created"]), font=self.f_label, text_color=C["muted"]).pack(side="right")

        def open_(e=None):
            self.open_history(it)
        for w in (row, top, src, res, bot):
            w.bind("<Button-1>", open_)
        row.bind("<Enter>", lambda e: row.configure(border_color=C["primary"]))
        row.bind("<Leave>", lambda e: row.configure(border_color=C["outline"]))

    def open_history(self, it):
        r = it["result"]
        if it["kind"] == "translate":
            self.show_view("translate")
            self.tr_in.delete("1.0", "end")
            self.tr_in.insert("1.0", it["source"])
            self.tr_count.configure(text=str(len(it["source"])))
            self.tr_err.pack_forget()
            self.render_langbar(r.get("src"))
            self.tone = r.get("tone", "formal")
            self.seg_tone.set(self.tone.capitalize())
            self.show_translate(r)
        else:
            self.show_view("grammar")
            self.gr_in.delete("1.0", "end")
            self.gr_in.insert("1.0", it["source"])
            self.gr_count.configure(text=str(len(it["source"])))
            self.gr_err.pack_forget()
            self.show_grammar(r)

    def clear_history(self):
        b = self.btn_clear_hist
        if getattr(b, "_armed", False):
            self.app.history.clear()
            b._armed = False
            b.configure(text="Clear all")
            self.load_history()
        else:
            b._armed = True
            b.configure(text="Click again to confirm")
            self.root.after(3000, lambda: (setattr(b, "_armed", False), b.configure(text="Clear all")))

    # ================= hotkey recorder =================

    def record_hotkey(self, key):
        if self._recording:
            return
        self._recording = key
        self.app.hotkeys.register({})  # pause global hotkeys while recording
        self.hk_btns[key].configure(text="Press keys…", border_color=C["primary"])
        self.root.focus_force()

    def _on_record_key(self, e):
        key = self._recording
        if e.keysym == "Escape":
            return self._finish_record(None)
        if e.keysym in ("Control_L", "Control_R", "Alt_L", "Alt_R", "Shift_L", "Shift_R", "Win_L", "Win_R"):
            return "break"
        parts = []
        if e.state & 0x4:
            parts.append("ctrl")
        if e.state & 0x20000:
            parts.append("alt")
        if e.state & 0x1:
            parts.append("shift")
        if not parts:
            self.toast("Use at least one modifier (Ctrl / Alt / Shift)")
            return "break"
        name = {"Return": "enter", "space": "space", "Tab": "tab"}.get(e.keysym, e.keysym.lower())
        self._finish_record("+".join(parts + [name]))
        return "break"

    def _finish_record(self, combo):
        key, self._recording = self._recording, None
        if combo:
            self.save({key: combo})
        else:
            self.app.apply_hotkeys()
        self.render_settings()
        return "break"

    # ================= keys, events, window =================

    def _bind_keys(self):
        r = self.root

        def run(e=None):
            if self.view == "translate":
                self.run_translate()
            elif self.view == "grammar":
                self.run_grammar()
            return "break"

        for t in (self.tr_in, self.gr_in):
            t.bind("<Control-Return>", run)
        r.bind("<Control-Return>", run)
        r.bind("<Control-Key-1>", lambda e: self.show_view("translate"))
        r.bind("<Control-Key-2>", lambda e: self.show_view("grammar"))

        def key(e):
            if self._recording:
                return self._on_record_key(e)
            if e.keysym == "Escape":
                self.app.cancel()
                self.app.stop_speaking()
                self.hide()
        r.bind_all("<KeyPress>", key, add="+")

    def _poll(self):
        try:
            while True:
                msg = self.q.get_nowait()
                if msg[0] == "event":
                    self._handle(msg[1])
                elif msg[0] == "hotkey":
                    self._hotkey(msg[1], msg[2])
                elif msg[0] == "show":
                    self.show()
                elif msg[0] == "tts":
                    self._on_tts(msg[1], msg[2])
                elif msg[0] == "quit":
                    self.quit()
        except queue.Empty:
            pass
        self.root.after(40, self._poll)

    def _handle(self, e):
        kind = e["kind"]
        if e["job"] != self.job.get(kind):
            return
        out = self.tr_out if kind == "translate" else self.gr_out
        meta = self.tr_meta if kind == "translate" else self.gr_meta
        if e["type"] == "status":
            self.set_text(out, "")
            meta.configure(text=e["message"])
        elif e["type"] == "chunk":
            self.set_text(out, e["text"] + " ▍")
        elif e["type"] == "done":
            (self.show_translate if kind == "translate" else self.show_grammar)(e["result"])
        elif e["type"] == "error":
            self._stop(kind)
            self.set_text(out, "")
            meta.configure(text="")
            err = self.tr_err if kind == "translate" else self.gr_err
            err.msg.configure(text=e["message"])
            err.pack(fill="x", pady=(10, 0), after=self.tr_card if kind == "translate" else self.gr_card)

    def _hotkey(self, tab, text):
        self.show()
        self.show_view(tab)
        box = self.tr_in if tab == "translate" else self.gr_in
        if text:
            box.delete("1.0", "end")
            box.insert("1.0", text)
            (self._on_tr_input if tab == "translate" else self._on_gr_input)()
            (self.run_translate if tab == "translate" else self.run_grammar)()
        else:
            box._textbox.tag_add("sel", "1.0", "end")

    def show(self):
        r = self.root
        r.deiconify()
        r.lift()
        r.attributes("-topmost", True)
        if not self.app.settings["always_on_top"]:
            r.after(250, lambda: r.attributes("-topmost", False))
        r.focus_force()
        (self.tr_in if self.view == "translate" else self.gr_in).focus_set()

    def hide(self):
        self.app.stop_speaking()
        self.root.withdraw()
        self.root.after(800, _trim_memory)

    def quit(self):
        try:
            if self.tray:
                self.tray.stop()
        finally:
            self.root.destroy()

    # ================= pronunciation =================

    def speak_btn(self, master, get_speech, size=24):
        """Speaker button. get_speech() -> (text, lang). Clicking while it plays stops it."""
        b = ctk.CTkButton(master, text=ICON["volume"], font=self.f_icon_s, width=size, height=size, corner_radius=6,
                          fg_color="transparent", hover_color=C["subtle"], text_color=C["muted"])
        b.configure(command=lambda: self.toggle_speak(b, get_speech))
        return b

    def toggle_speak(self, btn, get_speech):
        if self._speak_btn is btn:
            self.app.stop_speaking()
            return
        text, lang = get_speech()
        if not (text or "").strip():
            return self.toast("Nothing to read yet")
        self._set_speak_btn(btn)
        self.app.speak(text, lang)

    def _set_speak_btn(self, btn):
        old, self._speak_btn = self._speak_btn, btn
        if old is not None and old.winfo_exists():
            old.configure(text=ICON["volume"], text_color=C["muted"], fg_color="transparent")
        if btn is not None:
            btn.configure(text=ICON["stop"], text_color=C["primary"], fg_color=C["primary_cont"])

    def _on_tts(self, playing, error):
        if error:
            self.toast(error, 4000)
        if not playing:
            self._set_speak_btn(None)

    def toggle_speed(self):
        slow = not self.app.settings["tts_slow"]
        self.save({"tts_slow": slow})
        self.toast("Pronunciation speed: 0.75×" if slow else "Pronunciation speed: 1×")

    @staticmethod
    def _selected(box) -> str:
        try:
            return box._textbox.get("sel.first", "sel.last")
        except tk.TclError:
            return ""

    def _speech_tr_in(self):
        text = self._selected(self.tr_in) or self.tr_in.get("1.0", "end-1c")
        return text, detect(text)

    def _speech_tr_out(self):
        t = self.last_tr
        text = self._selected(self.tr_out) or (t["translation"] if t else "")
        return text, (t["tgt"] if t else detect(text))

    def _speech_gr_out(self):
        text = self._selected(self.gr_out) or (self.last_gr["corrected"] if self.last_gr else "")
        return text, "en"

    # ================= misc =================

    def clear(self, box):
        box.delete("1.0", "end")
        (self._on_tr_input if box is self.tr_in else self._on_gr_input)()
        box.focus_set()

    def copy(self, text):
        if text:
            pyperclip.copy(text)
            self.toast("✓  Copied to clipboard")

    def toast(self, msg, ms=1800):
        self.toast_lbl.configure(text=f"   {msg}   ")
        self.toast_lbl.place(relx=0.5, rely=1.0, y=-52, anchor="s")
        self.toast_lbl.lift()
        if self._toast_after:
            self.root.after_cancel(self._toast_after)
        self._toast_after = self.root.after(ms, self.toast_lbl.place_forget)

    def _debounce(self, name, ms, fn):
        h = self._debouncers.get(name)
        if h:
            self.root.after_cancel(h)
        self._debouncers[name] = self.root.after(ms, fn)

    def _sync_theme_extras(self):
        """Things CustomTkinter doesn't recolor itself: text tags and the native title bar."""
        mode = ctk.get_appearance_mode()
        if mode != self._mode_seen:
            self._mode_seen = mode
            i = 0 if mode == "Light" else 1
            for t in (self.gr_out,):
                t.tag_config("del", background=C["error_cont"][i], foreground=C["on_error_cont"][i], overstrike=True)
                t.tag_config("ins", background=C["success_cont"][i], foreground=C["on_success_cont"][i])
            _style_titlebar(self.root, dark=i == 1, caption=C["surface"][i], text=C["text"][i])
        self.root.after(1000, self._sync_theme_extras)  # follows Windows theme changes in "system" mode

    tray = None

    def run(self):
        self.root.mainloop()


def _style_titlebar(root, dark: bool, caption: str, text: str):
    """Match the native Windows 11 title bar to the app colors."""
    try:
        hwnd = ctypes.windll.user32.GetParent(root.winfo_id())
        dwm = ctypes.windll.dwmapi.DwmSetWindowAttribute

        def colorref(hex_):
            r, g, b = int(hex_[1:3], 16), int(hex_[3:5], 16), int(hex_[5:7], 16)
            return ctypes.c_int(r | (g << 8) | (b << 16))

        dwm(hwnd, 20, ctypes.byref(ctypes.c_int(1 if dark else 0)), 4)  # immersive dark mode
        dwm(hwnd, 35, ctypes.byref(colorref(caption)), 4)               # caption color
        dwm(hwnd, 36, ctypes.byref(colorref(text)), 4)                  # caption text color
    except (OSError, AttributeError):
        pass


def _trim_memory():
    """While hidden in the tray, give unused memory back to Windows."""
    gc.collect()
    try:
        from ctypes import wintypes
        k32, psapi = ctypes.windll.kernel32, ctypes.windll.psapi
        k32.GetCurrentProcess.restype = wintypes.HANDLE
        psapi.EmptyWorkingSet.argtypes = [wintypes.HANDLE]
        psapi.EmptyWorkingSet(k32.GetCurrentProcess())
    except (OSError, AttributeError):
        pass
