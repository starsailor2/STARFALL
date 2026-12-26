# Changelog

Each version's section becomes its GitHub Release notes.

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
