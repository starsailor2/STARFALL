# Changelog

Each version's section becomes its GitHub Release notes.

## 0.1.1

**Local models.** Starfall can now run on a model on your own PC, through [Ollama](https://ollama.com) or
[LM Studio](https://lmstudio.ai). Right-click the star, open **Settings**, and look under **Local models**:
Starfall lists the models your running server offers, and you can pick one as the fast or the deep model. If
your server is not on its usual port, type its address there. Steps look at your screen, so choose a model that
can see images (for example `qwen3-vl`). If the server is not running, Starfall uses your other model instead.

**Updating from 0.1.0:** run `starfall update` in any terminal, or run `Starfall-0.1.1-Setup.exe` below over
your current install. Your settings, voiceprint, downloaded speech models and API keys stay as they are.

## 0.1.0

The first release of Starfall: a voice assistant for Windows. Click the star, say what you want, and watch it
work your PC with your real mouse and keyboard.

**Install** (64-bit Windows 10 or 11, no administrator rights needed), using any one of these:

- **Installer:** download `Starfall-0.1.0-Setup.exe` below and run it.
- **One command** in PowerShell:
  `irm https://raw.githubusercontent.com/starsailor2/STARFALL/main/install.ps1 | iex`
- **Zip:** download `Starfall-0.1.0-win-x64.zip`, unzip it and double-click `Starfall.cmd`.

All three download about 1 GB on first setup: Python, the Freefall engine and the speech models, each
checksum-verified. After installing, the `starfall` command can start, stop, update, check (`starfall doctor`)
and uninstall Starfall.

**What it does**

- **Sees the whole window:** it reads every control's name and exact position in one call, and falls back to
  Windows' own text recognition when a window shows little text. It sends no screenshot while a password box is
  focused.
- **Handles big tasks:** a request becomes a step plan, and each step passes on what it found to the next. A
  failed step rewrites the rest of the plan (at most twice). "Compare" and "find out" requests read the pages
  and end with a written answer.
- **Shows its work:** a trail follows your pointer as it moves, and the target is marked and named ("Click ·
  Search"), with a ripple on each click. Answers, tables included, appear on a card next to the work.
- **Stays light:** about 110 MB of memory when idle. Speech recognition loads on your first click; what you
  say while it loads is kept. It is freed again after 5 minutes of not using Starfall.
- **Keeps tabs tidy:** it switches to a tab that is already open instead of opening another, and leaves your
  own tabs alone.
- **Runs locally:** speech recognition runs on your PC. The planning model is yours to pick: an API key
  (OpenAI, Anthropic, Gemini, OpenRouter) or a ChatGPT plan through the Codex CLI.

**Before you run it:** the installer is not code-signed, so Windows SmartScreen may say "Windows protected
your PC". Choose **More info → Run anyway**, or compare the file with `SHA256SUMS.txt` first.
