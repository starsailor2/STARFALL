# ✦ Starfall

**A voice assistant that works your Windows PC the way you would.** Click the star, say what you want ("search for
MrBeast on YouTube and open his latest video", "close the LinkedIn tab", "open Gmail and check mail from Amazon")
and watch it happen: your pointer glides to each button, clicks it, types, and checks the screen before the next step.

- **Hears you locally.** Speech recognition, the "you stopped talking" detection and a voiceprint that ignores other
  people all run on your PC. No audio ever leaves it.
- **Thinks in steps.** A request becomes a short plan ("1. open YouTube · 2. search MrBeast in YouTube's search box ·
  3. click his channel"), done one step at a time and checked on screen.
- **Acts like a person.** Keyboard for things that don't depend on where they are (shortcuts, typing), the visible
  pointer for anything on screen (buttons, results, a particular tab, a window's close button).
- **Stays out of the way.** One small floating star while it listens; a short note beside it; every click passes
  through both. Anything risky (sending, deleting, buying, posting) asks first, by voice or a click.
- **Keeps nothing.** No chat history. Model calls send your request and a screenshot to the model you chose; that's all.

> Status: personal project, early. Windows only, English speech, tested on a 2-core laptop with 8 GB RAM.

## Requirements

| | |
|---|---|
| System | 64-bit Windows 10 or 11 |
| Memory | 8 GB RAM; Starfall uses about 1 GB while running (the speech model is ~0.6–0.9 GB) |
| Disk | about 1 GB (plus 0.5 GB for the optional Codex CLI, 0.9 GB for the optional bench models) |
| Microphone | any: laptop, wired or Bluetooth headset. Starfall follows the one Windows is using |
| Python | [uv](https://docs.astral.sh/uv/) (recommended: it fetches Python 3.12 itself) or Python 3.12 with Tk |
| Browser | Google Chrome as the default browser works best (Edge works) |
| A model | at least one: an **API key** for OpenAI, Anthropic, Google Gemini or OpenRouter, and/or a **ChatGPT plan** through the [Codex CLI](https://github.com/openai/codex) (needs Node.js) |

Built-in Windows parts it uses: the .NET Framework 4 compiler (to build the browser helper), `tar`, PowerShell.

## Install

```powershell
git clone https://github.com/<you>/starfall.git
cd starfall
powershell -ExecutionPolicy Bypass -File setup.ps1
```

`setup.ps1` creates the Python environment, downloads the Freefall engine (checksum-verified) and the speech models,
and builds the browser helper. Nothing is installed system-wide; everything stays in the folder. Run it again any
time; finished parts are skipped. Options: `-Codex` (use a ChatGPT plan through the Codex CLI, after
`npm install -g @openai/codex` and `codex login`), `-BenchModels` (extra models for the hearing benches).

## First run

1. Double-click **`Starfall.cmd`**. A star appears at the bottom right of the screen.
2. Right-click it → **Settings**: paste an API key (stored encrypted in Windows Credential Manager, never in a file)
   and pick the *fast* model (API) and the *deep* model (ChatGPT plan via Codex, or another API model).
3. Click the star. The first time, one card asks to allow the microphone, the screen and the mouse/keyboard.
4. Optional but recommended: run **`hearing\Record.cmd`** once and read 41 short lines. It makes your voiceprint, so
   Starfall ignores TV and other people, and lets you measure how well it hears you (see [TESTING.md](TESTING.md)).

Daily use and how it thinks: **[STARFALL-GUIDE.md](STARFALL-GUIDE.md)**.

## Models

| Job | Model | Runs | Size |
|---|---|---|---|
| Speech to text | NVIDIA Parakeet-TDT 0.6B v2 (int8) | your PC (CPU) | 631 MB |
| "You stopped talking" | Silero VAD | your PC | 0.6 MB |
| Your voiceprint | WeSpeaker CAM++ | your PC | 29 MB |
| Is this for me, which steps | your **fast** model (e.g. `openai:gpt-6-luna`, `anthropic:claude-haiku-5-5`) | API | – |
| Doing each step (sees the screen) | fast model; **deep** model for research, writing, planning | API / ChatGPT plan | – |
| Answers in words | same | API / ChatGPT plan | – |

Each model falls back to the other when one is unavailable (usage limit, outage, missing key).

## Size

| Part | Size | In the repository? |
|---|---|---|
| Starfall's code, docs and tests | ~0.5 MB | yes |
| `.venv` (Python 3.12, sherpa-onnx, sounddevice, Pillow…) | ~120 MB | no, setup.ps1 |
| `runtime/` Freefall engine and its Python | 86 MB | no, setup.ps1 |
| `hearing/models` Parakeet, Silero, CAM++ | ~660 MB | no, setup.ps1 |
| `desktop/codex` Codex CLI copy (optional) | ~470 MB | no, `setup.ps1 -Codex` |
| Total installed | **about 0.9 GB** (1.4 GB with Codex) | |

## Privacy and safety

- **Audio stays on your PC.** Speech recognition and the voiceprint are local. Sentence audio exists only in memory.
- **What goes to a model:** your request as text and, for tasks on screen, a screenshot, to the provider you chose.
  Starfall's own star and notes are excluded from its screenshots.
- **Kept on your PC only, in `state/`:** settings, your voiceprint, your optional recordings and a size-capped session
  log of what was heard and done (for tuning; set `"session_log": false` in `state/settings.json` to turn it off).
  `state/` is never committed.
- **API keys** live in Windows Credential Manager (`Starfall/<KEY_NAME>`) and are given only to Starfall's workers.
- **Acting safely:** moving your mouse pauses it; Esc twice stops everything; sending, deleting, buying, posting and
  passwords always ask first; Starfall runs only a Codex binary nobody else can modify.

## How it fits together

| Path | What it is |
|---|---|
| `Starfall.cmd`, `setup.ps1`, `requirements.txt` | Launcher, installer, Python requirements |
| `desktop/starfall.py` | The app: the star, the session, understanding, step plans, model routing, workers, settings |
| `desktop/hud.py`, `desktop/layered.py` | The floating star and its note (click-through), the star artwork |
| `desktop/hearing.py`, `desktop/hearing_fix.py` | Hearing worker (microphone → Silero VAD → voiceprint → Parakeet) and word fixes |
| `desktop/intent.py`, `session_router.py`, `live_voice.py` | Is it for Starfall? act / answer? which steps? |
| `desktop/worker.py`, `live_desktop.py`, `conversation.py` | Engine workers: doing steps on screen; answers, routing |
| `desktop/quick_commands.py`, `daily_commands.py`, `app_launcher.py` | Instant commands, known sites and apps, windows |
| `desktop/browser_controls.py`, `BrowserControls.cs` | Reads pages, tabs and window buttons through Windows UI Automation |
| `desktop/providers.py`, `windows_codex.py` | Model chain and API keys; the trusted Codex binary |
| `desktop/knowledge/` | The playbook and flows the planner reads before every step |
| `hearing/` | Voice recorder, benches (accuracy, noise, voiceprint), live session report |
| `tests/` | Unit tests, the full-flow UI check, and `live_task.py` for a real end-to-end run |

## Tests

See [TESTING.md](TESTING.md): unit tests, the UI flow check, benches on your own recordings, live session reports,
and `tests\live_task.py "<request>"` for a real run on your desktop.

## Credits and licence

MIT, see [LICENSE](LICENSE). Built on [Freefall](https://github.com/walidboulanouar/freefall) (MIT) and
[sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx) with NVIDIA Parakeet, Silero VAD and WeSpeaker models:
sources, versions and licences in [PROVENANCE.md](PROVENANCE.md).
