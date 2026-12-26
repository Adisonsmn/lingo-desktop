# Lingo

**A lightweight Windows tray app for translating Indonesian ↔ English and checking English grammar, powered by Google Gemini.**

Select text in any app, press a hotkey, and Lingo shows the translation or the corrected sentence. In grammar mode it also explains each mistake, so you learn from it.

<p align="center">
  <img src="docs/screenshots/translate-light.png" width="260" alt="Translate (light)">
  <img src="docs/screenshots/grammar-dark.png" width="260" alt="Grammar check with explanations (dark)">
  <img src="docs/screenshots/history-light.png" width="260" alt="History (light)">
</p>

## Features

- **Translate Indonesian ↔ English** with automatic language detection, including slang and informal phrasing ("mager", "gue", "ga bisa").
- **Formal / Informal tone** (Formal by default): formal for work emails and official messages, informal for chatting with friends. Switching tone re-translates the same text right away.
- **"Refine with AI"** rewrites a translation so it sounds more natural to a native speaker, in the selected tone.
- **English grammar check** with two modes:
  - **Quick**: only the corrected sentence, with removed words in red and added words in green.
  - **Detailed**: adds a card per mistake (Grammar, Spelling, Word choice…) with a short explanation in Indonesian or English.
- **Pronunciation**: hear how a word or sentence is said. Speaker buttons on the translate input and result, the corrected sentence and every grammar fix. Select a single word first to hear only that word. Normal or 0.75× speed, US or UK accent.
  - **Windows voice** (default): free, offline and instant.
  - **Gemini voice** (optional): a natural, human-like voice (`gemini-3.8-flash-lite-tts`). Clips are cached, so replaying them is free and instant.
- **Global hotkeys**: select text anywhere and press `Ctrl+Alt+T` (translate) or `Ctrl+Alt+G` (grammar).
- **Streaming results**: text appears while the model is still writing.
- **Automatic model fallback**: if one Gemini model is busy, out of quota or too slow, Lingo switches to the other one.
- **History and cache**: everything is saved locally and searchable. Repeating the exact same request is instant and doesn't use your API quota.
- **Light, dark or system theme.**
- **Light on resources**: about 40 MB of RAM while open and about 5 MB while sitting in the tray.

## Requirements

- Windows 10 or 11
- [Python 3.10+](https://www.python.org/downloads/), with "Add python.exe to PATH" ticked during installation
- A **Gemini API key**: free from [Google AI Studio](https://aistudio.google.com/apikey)

## Quick start

```bat
git clone https://github.com/Adisonsmn/lingo-desktop.git
cd lingo-desktop
setup.bat
```

`setup.bat` creates a virtual environment, installs the dependencies and creates a `.env` file. Open `.env` and paste your key:

```env
API_KEY=your-gemini-api-key-here
```

Then start the app by double-clicking **`run.bat`**. Lingo opens and adds an icon to the system tray.

<details>
<summary>Manual setup (without setup.bat)</summary>

```bat
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
copy .env.example .env
rem edit .env and add your key, then:
.venv\Scripts\python main.py
```
</details>

## How to use

| Action | How |
|---|---|
| Translate text from any app | Select it, then press `Ctrl+Alt+T` |
| Check grammar of text from any app | Select it, then press `Ctrl+Alt+G` |
| Open Lingo without selected text | Press the hotkey with nothing selected (the input is empty, ready to type) |
| Run translate or check inside Lingo | `Ctrl+Enter` |
| Switch between Translate and Grammar | `Ctrl+1` / `Ctrl+2` |
| Hear the pronunciation | Click 🔊 (select a word first to hear just that word). Click again or press `Esc` to stop |
| Slow pronunciation | Click **1×** in the bottom bar to switch to **0.75×** |
| Hide to tray | `Esc` or the window's × button |
| Quit | Tray icon → **Quit**, or Settings → **Quit Lingo** |

Lingo has to be running (in the tray) for the hotkeys to work. Turn on **Settings → Start with Windows** so it is always ready.

## Settings

| Setting | Default | Notes |
|---|---|---|
| Translate model | `gemini-3.5-flash-lite` | Fast and cheap, good for translation |
| Grammar model | `gemini-4-hydrogen` | Also used for "Refine with AI". Switch to `gemini-3.5-flash-lite` if it is often busy |
| Hotkeys | `Ctrl+Alt+T`, `Ctrl+Alt+G` | Click the field and press a new combination |
| Explanations | Indonesia | Language of the grammar explanations |
| Theme | System | Light / Dark / System |
| Start with Windows, Always on top, Auto-copy result | Off | |
| Voice | Windows | **Windows**: free and offline. **Gemini**: natural voice, uses your API quota (about $0.0015 per 10 seconds of audio on the paid tier, free on the free tier) |
| English accent | US | US or UK voice |
| Gemini voice | Kore | Voice used when Voice is Gemini |

**Indonesian pronunciation:** Windows ships with English voices only. Without an Indonesian voice, Lingo reads Indonesian text with Gemini. To use a free offline voice instead, add one in **Windows Settings → Time & language → Speech → Add voices → Indonesian**, then restart Lingo.

In **Settings → API**, edit the masked **API key** field and select **Save** to update the key in `.env` and apply it immediately. **Show** reveals the full key only in the field; the key does not identify the Google account.

You can type any Gemini model name into the model fields. Settings are stored in `%APPDATA%\Lingo\settings.json`.

## Build a standalone .exe (optional)

```bat
build.bat
```

This creates `dist\Lingo\Lingo.exe` (about 47 MB) with PyInstaller and copies your `.env` next to it. You can then run Lingo without Python. Don't share the `dist` folder: it contains your API key.

## Troubleshooting

| Problem | Fix |
|---|---|
| Hotkey does nothing | Make sure Lingo is running (tray icon). If Lingo shows "Hotkey sudah dipakai aplikasi lain", another app already owns that combination: pick a different one in Settings |
| Selected text isn't picked up | Windows doesn't let Lingo copy from apps running as administrator. Start Lingo as administrator too, or paste the text manually |
| "API key belum ada" / "API key tidak valid" | Check `API_KEY` in `.env` (next to `main.py`, or next to `Lingo.exe`), then restart Lingo |
| "Server Gemini sedang sibuk" (503) or "Kuota/rate limit habis" (429) | Gemini is overloaded or your free-tier quota is used up. Wait a moment, or pick another model in Settings |
| No sound from 🔊 | Check the Windows volume and output device. With the Gemini voice, Lingo falls back to the Windows voice if Gemini fails (for example, quota used up) |
| Something else went wrong | See the log file at `%APPDATA%\Lingo\lingo.log` |

## Privacy

- Text you translate or check is sent to the **Google Gemini API** and is subject to [Google's API terms](https://ai.google.dev/gemini-api/terms). On the free tier, Google may use the data to improve its products.
- With the Gemini voice, the text being read aloud is also sent to Gemini. The Windows voice works fully offline.
- History, settings and cached audio are stored **only on your computer** in `%APPDATA%\Lingo` (`history.db`, `settings.json`, `audio\`). Use **History → Clear all** to delete the history.
- Your API key stays in `.env`, which is excluded from git by `.gitignore`.

## Project structure

```
main.py            entry point: single instance, tray, hotkeys, error log
app/ui.py          CustomTkinter UI (light/dark design tokens)
app/core.py        app logic: AI jobs in threads, model fallback, cache
app/llm.py         Gemini REST + streaming (standard library only), prompts, grammar parsing, word diff
app/system.py      global hotkeys, reading the selected text, tray icon, autostart, single instance
app/tts.py         pronunciation: Windows voices (SAPI) and Gemini TTS with an audio cache
app/history.py     history and cache (SQLite)
app/langdetect.py  offline Indonesian/English detection
assets/            app icon
setup.bat          one-time setup
run.bat            start without a console window
build.bat          build dist\Lingo\Lingo.exe
```

**How the hotkey works:** Lingo registers the shortcut with Windows (`RegisterHotKey`), so the focused app never receives it (no clash with browser shortcuts). When pressed, Lingo sends `Ctrl+C` to the focused app to copy the selected text, restores your previous clipboard text, then opens and runs the request.

## License

[MIT](LICENSE) © 2026 Adisonsmn
