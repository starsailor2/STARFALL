<p align="center">
  <img src="docs/assets/banner.png" alt="Starfall: talk to your Windows PC and watch it do the work" width="100%">
</p>

<p align="center">
  <a href="#-quick-start"><img alt="Windows 10 and 11" src="https://img.shields.io/badge/Windows-10%20%7C%2011-17171b?style=flat-square&logo=windows&logoColor=f4b47e"></a>
  <a href="#requirements"><img alt="Python 3.12" src="https://img.shields.io/badge/Python-3.12-17171b?style=flat-square&logo=python&logoColor=f4b47e"></a>
  <a href="#-how-well-it-hears"><img alt="Speech on device" src="https://img.shields.io/badge/speech-on%20device-17171b?style=flat-square&logo=audiomack&logoColor=f4b47e"></a>
  <a href="https://github.com/starsailor2/STARFALL/releases/latest"><img alt="Latest release" src="https://img.shields.io/github/v/release/starsailor2/STARFALL?style=flat-square&color=17171b&label=release&labelColor=17171b&logo=github&logoColor=f4b47e"></a>
  <a href="LICENSE"><img alt="MIT licence" src="https://img.shields.io/badge/licence-MIT-17171b?style=flat-square"></a>
  <img alt="Status: early" src="https://img.shields.io/badge/status-early%2C%20personal-e98d54?style=flat-square">
</p>

<p align="center">
  <a href="https://github.com/starsailor2/STARFALL/releases/download/v0.1.0/Starfall-0.1.0-Setup.exe"><b>Download for Windows</b></a> ·
  <a href="#-quick-start">Install</a> ·
  <a href="#-see-it-work">See it work</a> ·
  <a href="#-how-it-works">How it works</a> ·
  <a href="STARFALL-GUIDE.md">Daily guide</a> ·
  <a href="docs/ARCHITECTURE.md">Architecture</a> ·
  <a href="TESTING.md">Testing</a> ·
  <a href="#-troubleshooting">Troubleshooting</a>
</p>

**Starfall is a voice assistant that works your Windows PC the way you would.** Click the star and say what you want,
for example *"search for MrBeast on YouTube, open his channel and play his latest video"*. Your pointer then glides to each
button and clicks it. Starfall types, and checks the screen before the next step.

<p align="center">
  <img src="docs/assets/starfall-film.gif" alt="A one-minute animated film: Starfall searches Amazon in its own search box, compares a price on Amazon and Flipkart and answers in a card, writes a list in Notepad, sums up an article, and asks before sending an email" width="100%">
  <br>
  <sub><b>Five things Starfall does, in one minute.</b> An animated film made in code (Tailwind CSS and Three.js), with example data. The star, its states, the trail, chips, step list and cards follow Starfall's own artwork.</sub>
</p>

## ✦ What it does

<table>
<tr>
<td width="50%" valign="top"><img src="docs/assets/icons/hear.svg" width="40" align="left" alt="">&nbsp;<b>Hears you on your PC</b><br>&nbsp;Speech to text, end-of-sentence detection and a voiceprint that ignores other people all run locally. No audio leaves the PC.</td>
<td width="50%" valign="top"><img src="docs/assets/icons/plan.svg" width="40" align="left" alt="">&nbsp;<b>Thinks in steps</b><br>&nbsp;A request becomes a short plan (1. open YouTube · 2. search in YouTube's own box · 3. click the channel). It does one step at a time and checks each on screen.</td>
</tr>
<tr>
<td valign="top"><img src="docs/assets/icons/pointer.svg" width="40" align="left" alt="">&nbsp;<b>Acts like a person</b><br>&nbsp;It uses the keyboard when location doesn't matter (shortcuts, typing) and your real, visible pointer for anything on screen: buttons, results, a tab, a window's ×.</td>
<td valign="top"><img src="docs/assets/icons/star.svg" width="40" align="left" alt="">&nbsp;<b>Stays out of the way</b><br>&nbsp;One small floating star and a short note. Clicks pass through both and they never take focus. The star says what it's doing: Listening, Hearing you, Thinking or Working.</td>
</tr>
<tr>
<td valign="top"><img src="docs/assets/icons/ask.svg" width="40" align="left" alt="">&nbsp;<b>Asks before risky actions</b><br>&nbsp;Sending, deleting, buying, posting and passwords get a card first. Answer it by voice ("yes" / "no") or with a click. Moving your mouse pauses Starfall; Esc twice stops it.</td>
<td valign="top"><img src="docs/assets/icons/nothing.svg" width="40" align="left" alt="">&nbsp;<b>Memory you control</b><br>&nbsp;Save a completed task with “Starfall, remember that as morning.” Review the steps before saving. Right-click the star and choose Memory to edit or forget them.</td>
</tr>
<tr>
<td valign="top"><img src="docs/assets/icons/fast.svg" width="40" align="left" alt="">&nbsp;<b>Fast where it can be</b><br>&nbsp;Known commands ("open Gmail", "close this tab", "scroll down") run without a model, about 1 s after you stop talking. A native Rust face draws the star at 60 fps, and model connections stay warm.</td>
<td valign="top"><img src="docs/assets/icons/keys.svg" width="40" align="left" alt="">&nbsp;<b>Your choice of model</b><br>&nbsp;OpenAI, Anthropic, Google Gemini or OpenRouter with your API key, or a ChatGPT plan through the Codex CLI. Each model falls back to the other.</td>
</tr>
</table>

### ⚡ The native face (Rust)

The star, its states, the notes, the Allow / Cancel card and the glow round the screen are drawn by
`starfall-face.exe`, a small native program written in Rust ([face/](face/)). It starts Starfall's Python brain
in the background, so the star is there at once, and it animates in step with your screen. The brain keeps
doing the listening, understanding and planning.

| Measured on a 2-core laptop | Python-drawn star | Native face |
|---|---|---|
| Star on screen after you start Starfall | 0.52–0.60 s | **0.18–0.19 s** |
| Drawing one frame of the star | 7.7 ms | **0.5 ms** |
| Animation | ~20 frames a second | **~60 fps** (with the screen's refresh) |
| Program size | – | 0.8 MB |

`setup.ps1` builds the face when Rust is installed (`setup.ps1 -Rust` installs it for your user; no Visual Studio
needed). Without it, Starfall draws its star with Python, exactly as before. How the two talk:
[docs/ARCHITECTURE.md § 9](docs/ARCHITECTURE.md#9-the-native-face-face-rust).

Most of the waiting in a task is the model itself (about 2 s to decide and about 2 s per step on screen), so the
face makes Starfall feel quicker and smoother rather than shortening those. To trim them, Starfall keeps its model
connections open for 60 s and opens the connection while you are still talking.

> [!NOTE]
> Status: a personal project at an early stage. Windows only, English speech. Tested on a 2-core laptop with 8 GB RAM.

## ⚡ Quick start

Starfall runs on 64-bit Windows 10 or 11 and needs no administrator rights. Pick one of these ways to install it.

**Latest release: [Starfall 0.1.0](https://github.com/starsailor2/STARFALL/releases/tag/v0.1.0)**

| File | Size | What it is |
|---|---|---|
| [**Starfall-0.1.0-Setup.exe**](https://github.com/starsailor2/STARFALL/releases/download/v0.1.0/Starfall-0.1.0-Setup.exe) | 2.8 MB | The installer: run it and follow the steps |
| [**Starfall-0.1.0-win-x64.zip**](https://github.com/starsailor2/STARFALL/releases/download/v0.1.0/Starfall-0.1.0-win-x64.zip) | 1 MB | The same app as a zip: unzip it and double-click `Starfall.cmd` |
| [SHA256SUMS.txt](https://github.com/starsailor2/STARFALL/releases/download/v0.1.0/SHA256SUMS.txt) | | Checksums of both files |

Older versions and their notes are on the [releases page](https://github.com/starsailor2/STARFALL/releases).

| | How | Best for |
|---|---|---|
| **Installer** | Download [Starfall-0.1.0-Setup.exe](https://github.com/starsailor2/STARFALL/releases/download/v0.1.0/Starfall-0.1.0-Setup.exe) and run it | Most people |
| **One command** | `irm https://raw.githubusercontent.com/starsailor2/STARFALL/main/install.ps1 \| iex` in PowerShell | People who like a terminal |
| **Zip** | Download [Starfall-0.1.0-win-x64.zip](https://github.com/starsailor2/STARFALL/releases/download/v0.1.0/Starfall-0.1.0-win-x64.zip), unzip it and double-click `Starfall.cmd` | A portable copy in a folder you choose |
| **Source** | `git clone`, then `setup.ps1` (see below) | Changing Starfall itself |

All three release options install the same package. On first setup they download about 1 GB: Python, the Freefall
engine and the speech models, each from its own publisher and checksum-verified. The package already contains the
native face and the browser helper, so you don't need Rust or a compiler.

The installer and the one command put Starfall in `%USERPROFILE%\Starfall`. They also add a **Start Menu shortcut**
and the **`starfall` command**. Those two are the only changes made outside that folder, and uninstalling removes
them.

> **"Windows protected your PC"?** The installer is not code-signed yet. Choose **More info → Run anyway**, or
> first compare the file with the release's `SHA256SUMS.txt` by running `Get-FileHash .\Starfall-*-Setup.exe`.

<details>
<summary><b>One-command options</b></summary>

Set any of these in the same PowerShell window before running the command:

```powershell
$env:STARFALL_DIR = 'D:\Starfall'     # another folder
$env:STARFALL_VERSION = '0.1.0'       # a given release; 'main' = the newest source, built on your PC
$env:STARFALL_CODEX = '1'             # also use a ChatGPT plan through the Codex CLI
$env:STARFALL_PACKAGE = 'C:\Downloads\Starfall-0.1.0-win-x64.zip'   # install a package you already downloaded
```

</details>

### The `starfall` command

| Command | What it does |
|---|---|
| `starfall` | Starts Starfall: the star appears at the bottom right |
| `starfall stop` | Stops it, and only its own programs |
| `starfall update` | Installs the latest release. Your settings, voiceprint and downloads stay. `starfall update 0.1.0` installs a given version |
| `starfall version` | Shows this version and the latest one on GitHub |
| `starfall doctor` | Checks every part (Python, engine, models, helper, face, microphone) and changes nothing |
| `starfall setup -Codex` | Runs `setup.ps1` again with its options |
| `starfall uninstall` | Removes Starfall, its shortcut and the command. API keys stay in Windows Credential Manager |

You can also uninstall from **Settings → Apps** if you used the installer.

<details>
<summary><b>From source, with git</b></summary>

```powershell
git clone https://github.com/starsailor2/STARFALL.git
cd STARFALL
powershell -ExecutionPolicy Bypass -File setup.ps1 -Rust
powershell -ExecutionPolicy Bypass -File tools\starfall.ps1 register   # optional: Start Menu + the starfall command
```

`-Rust` installs Rust for your user so that `setup.ps1` builds the native face. Without it, Starfall draws its
star with Python.

</details>

`setup.ps1` does four things:

- creates the Python environment;
- downloads the Freefall engine (checksum-verified) and the speech models;
- builds the browser helper;
- skips anything already done, so you can run it again at any time.

Nothing is installed system-wide: there are no services and no PATH or registry changes. Everything stays in the folder.

| `setup.ps1` option | What it adds |
|---|---|
| *(none)* | The app, about 1 GB |
| `-Codex` | Uses a ChatGPT plan through the Codex CLI. Do `npm install -g @openai/codex` and `codex login` first |
| `-BenchModels` | Moonshine, Whisper and other models that the hearing benches compare against |
| `-SkipModels` | Everything except the speech models |
| `-Rust` | Installs Rust for your user (checksum-verified, about 1 GB) so the native face is built. If Rust is already installed, the face is built anyway |

### Requirements

| | |
|---|---|
| System | 64-bit Windows 10 or 11 |
| Memory | 8 GB RAM. Idle, Starfall uses about 110 MB and about 0.5 % of one CPU core. The speech model (about 0.84 GB) loads on your first click: the microphone opens in about 1.6 s and keeps what you say while it loads (5-8 s), and it is freed 5 minutes after you stop. Set `"keep_hearing_loaded": true` in `state/settings.json` to keep it loaded A session adds the desktop worker and, with a ChatGPT plan, one Codex app-server (about 60 MB) that stops when the session ends |
| Disk | About 1 GB, plus 0.5 GB for the optional Codex CLI and 0.9 GB for the optional bench models |
| Microphone | Any: laptop, wired or Bluetooth headset. Starfall follows the one Windows is using |
| Python | Nothing to install: setup uses [uv](https://docs.astral.sh/uv/) or Python 3.12 if you have them, otherwise it fetches uv (checksum-verified) and Python 3.12 into the Starfall folder |
| Browser | Google Chrome as the default browser works best. Edge works too |
| Optional: Rust | Only when building from source: release packages already include the native face (the star appears in about 0.2 s and animates at 60 fps). `setup.ps1 -Rust` installs it; no Visual Studio needed |
| A model | At least one: an **API key** for OpenAI, Anthropic, Google Gemini or OpenRouter, and/or a **ChatGPT plan** through the [Codex CLI](https://github.com/openai/codex) (needs Node.js) |

It also uses parts that come with Windows: the .NET Framework 4 compiler (to build the browser helper), `tar` and
PowerShell.

## 🚀 First run

1. Double-click **`Starfall.cmd`**. A star appears at the bottom right of the screen.
2. Right-click it → **Settings**. Paste an API key; it is stored encrypted in Windows Credential Manager, never in a
   file. Then pick the *fast* model and the *deep* model.
3. Click the star (or press **Ctrl + Space**). The first time only, one card asks to allow the microphone, the screen
   and the mouse and keyboard.
4. Just talk. To stop, click the star again.
5. Optional but recommended: run **`hearing\Record.cmd`** once and read 41 short lines (about 10 minutes). This makes
   your voiceprint, so Starfall ignores the TV and other people. It also lets you measure how well Starfall hears you.

<p align="center"><img src="docs/assets/ui-moments.png" alt="Five things Starfall's face draws during a task: the step checklist with the current step lit, brackets and a 'Click · Search box' chip on its target, the typing chip showing the words as they go in, an answer card with a price table, and an approval card with Cancel and Allow" width="100%"></p>

<p align="center"><img src="docs/assets/star-states.gif" alt="The floating star's six states with their labels (Getting ready, Listening, Hearing you, Thinking, Working, Paused) and the button's three states (ready, session on, working)" width="100%"></p>

### Things to say

| You say | What happens | Path |
|---|---|---|
| "open YouTube", "open Notepad", "open my downloads" | Opens it, or switches to a YouTube tab that is already open | instant |
| "new tab", "close this tab", "go back", "scroll down", "zoom in" | Done with the keyboard or the window's own buttons | instant |
| "close the LinkedIn tab", "switch to the WhatsApp tab" | Finds that tab and uses the pointer on it | instant / model |
| "search for MrBeast on YouTube and open his channel" | A 3-step plan, using YouTube's own search box | plan |
| "open Gmail and check mail from Amazon" | A plan, read on screen | plan |
| "what's the capital of Japan", "can you see me?" | An answer in the note, with the screen if needed | answer |
| "research the best laptops under 80k and compare them" | Goes to the *deep* model | answer |
| "stop" · "yes" / "no" · "no, use Edge instead" | Stops at once, answers a question, or replaces the task | instant |

Hotkeys: **Ctrl + Space** works like clicking the star; Ctrl + Shift + L, Ctrl + Alt + S and Ctrl + Alt + Shift + Space
do the same. If Ctrl + Space is taken, Starfall uses Ctrl + Shift + Space instead. **Esc twice** stops everything.

**Chrome tab shortcuts** can also run while the star is idle. Save a phrase such as “Starfall, wake up”
in **Memory** and enable idle listening from the star’s right-click menu. A green mic badge shows when
the microphone is listening locally for shortcuts. Say “Starfall, stop listening” to pause.
[Set up a morning routine](STARFALL-GUIDE.md#open-a-set-of-chrome-tabs-by-voice).

## 🎬 See it work

The film at the top shows five requests, each the way Starfall handles it:

| # | You say | What Starfall does |
|---|---|---|
| 1 | "Search Amazon for wireless earbuds" | Types `amazon.in` in the address bar, then uses **Amazon's own search box**, not Google. Before each click it marks the target with brackets and a chip ("Click · Search amazon.in"); the pointer leaves a trail and each click a ripple |
| 2 | "Compare the price of AirPods Pro on Amazon and Flipkart" | Plans six steps, reads the price on each site, keeps notes from step to step, then answers in a **card with a table** beside the work |
| 3 | "Open Notepad and write a shopping list" | Works in desktop apps as well as the browser. The typing chip shows the words as they go in |
| 4 | "Summarize this article" | Scrolls through the page, then answers in a card |
| 5 | "Send the email to Priya" | Stops before anything risky and shows an approval card. You answer "yes" or "no" out loud |

The film is an illustration with example data: the sites and prices are examples, and the windows are drawn in code.
To watch Starfall do a request for real on your own PC, run `tests/live_task.py` (see [Tests](#-tests)).

> [!IMPORTANT]
> **Why you can't see Starfall in a normal screenshot.** Starfall hides its own windows (the star, the note, the cards,
> the trail and the warm "in control" border) from **every** screen capture. The native face calls
> `SetWindowDisplayAffinity` with `WDA_EXCLUDEFROMCAPTURE` so that the model never sees or clicks its own overlay
> ([face/src/win.rs](face/src/win.rs)). PrintScreen, the Snipping Tool and screen recorders leave them out too. To
> record a demo with the overlay visible, start Starfall with `STARFALL_CAPTURE_OVERLAY=1`. The pictures on this page
> come from the face's own drawing code (`starfall-face --render`), not from screenshots.

### Proof that it listens

This is what a real session looked like, as Starfall logged it and as
[`hearing/live_report.py`](hearing/live_report.py) prints it. Each entry shows:

- the exact words heard;
- how long after you stopped talking the words were ready;
- your voice score and the room's signal-to-noise ratio;
- what happened next. Note the sound it **dropped because it was not your voice** (score 0.02).

<p align="center"><img src="docs/assets/live-session.png" alt="live_report.py output from a real session: sentences heard, timings, a sentence dropped as not your voice, tasks and answers" width="100%"></p>

Run it on your own sessions with `.venv\Scripts\python.exe hearing\live_report.py --last 40`.

## 🧠 How it works

```mermaid
flowchart TD
  MIC["🎙️ Microphone"] --> VAD["Silero VAD<br/>start / stop of speech"]
  VAD --> VP{"Voiceprint<br/>is it you?"}
  VP -- "no: TV, other people" --> DROP["dropped"]
  VP -- yes --> ASR["Parakeet<br/>words in ~0.5 s"]
  ASR --> KNOWN{"Known<br/>command?"}
  KNOWN -- yes --> RUN["runs at once<br/>no model"]
  KNOWN -- no --> FAST["Fast model<br/>for me? act or answer?"]
  FAST -- answer --> NOTE["answer in the note"]
  FAST -- act --> PLAN["Plan<br/>step 1, 2, 3…"]
  PLAN --> STEP["Each step<br/>screenshot → act → check"]
  STEP -- "risky" --> ASK["asks first"]
  STEP --> DONE["next step or done"]
```

The parts on your PC are separate processes that talk in JSON lines over pipes. The native face (Rust) draws
everything you see; without it, `starfall.py` draws the star itself.

```mermaid
flowchart LR
  FACE["starfall-face.exe (Rust)<br/>star, notes, glow, hotkeys, 60 fps"]
  subgraph VENV[".venv, Python 3.12"]
    APP["starfall.py<br/>sessions, routing, plans"]
    HEAR["hearing.py<br/>mic, VAD, voiceprint, Parakeet"]
  end
  subgraph ENGINE["Freefall engine, its own Python"]
    CHAT["chat worker<br/>answers, intent"]
    DESK["desktop worker<br/>sees the screen, acts"]
  end
  UIA["BrowserControls.exe<br/>tabs, buttons, page controls"]
  MODELS["Your model<br/>API or ChatGPT plan"]
  FACE <--> APP
  APP <--> HEAR
  APP <--> CHAT
  APP <--> DESK
  DESK <--> UIA
  CHAT --> MODELS
  DESK --> MODELS
```

| Stage | What happens | Why |
|---|---|---|
| Hear | Silero VAD ends a sentence after a 0.5 s pause. A loudness gate stops TV and other voices from holding it open | Shorter pauses cut sentences in two (measured on real recordings) |
| Is it you | A CAM++ voiceprint compares each sentence with yours, learned per microphone | Other people and the TV never become commands |
| Words | Parakeet writes the sentence on your PC; [`hearing_fix.py`](desktop/hearing_fix.py) repairs the wake word and app names | 19/19 commands exact on the author's recordings; audio never leaves the PC |
| Instant | Known commands run without a model: apps, sites, tabs, window buttons, scrolling, shortcuts | ~0.1–1 s |
| Understand | The fast model decides whether it's for Starfall, whether to act or answer, and the ordered steps | One call, ~1.5–3 s |
| Plan | Steps run one at a time ("Step 2/5" in the note). Each step knows the whole goal; a failed step is retried once | Like a person: look, act, check |
| Act | The planner sees a screenshot, the page's named controls and the window's tabs and buttons, and writes one action at a time | Exact positions, no blind clicking |

**Keyboard or pointer?** The question is whether the action depends on *where* something is on screen.

- **No → keyboard:** shortcuts, opening apps and sites, typing into a field that is already active.
- **Yes → the pointer:** it glides there visibly and rests a moment, so hover effects such as a tab's × appear. Then
  it clicks.

Learn more:

- [STARFALL-GUIDE.md](STARFALL-GUIDE.md): daily use, speaking while it works, microphones, adding your own flows.
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md): processes, message types, the life of one request, the command
  language and safety gate, model routing, the session log and extension points.

## 📈 How well it hears

<p align="center"><img src="docs/assets/hearing-bench.png" alt="Bar chart: words heard right, from 97.9% clean down to 0.5% with other voices at 10 dB" width="100%"></p>

These numbers come from the author's own 41 recorded lines on a laptop microphone, through the live pipeline. Fan
noise and hiss cost a little. Other people talking at nearly your volume is the hard case: there, the voiceprint drops
sentences it can't attribute to you instead of acting on them. Measure your own voice and room with the benches in
[TESTING.md](TESTING.md) and [hearing/README.md](hearing/README.md).

| Speed you can expect (2-core laptop, API model) | Time |
|---|---|
| Time, date, sums | Instant |
| Words ready after you stop speaking | ~1 s |
| Known commands (open, tabs, window buttons, scroll) | ~1–2 s after you stop |
| A question answered | ~3–5 s |
| A multi-step task | ~5–20 s per step on screen; most of it is the model looking at the screenshot |

## 🧩 Models

| Job | Model | Runs | Size |
|---|---|---|---|
| Speech to text | NVIDIA Parakeet-TDT 0.6B v2 (int8) | your PC (CPU) | 631 MB |
| "You stopped talking" | Silero VAD | your PC | 0.6 MB |
| Your voiceprint | WeSpeaker CAM++ | your PC | 29 MB |
| Is this for me, which steps | your **fast** model (e.g. `openai:gpt-6-luna`, `anthropic:claude-haiku-5-5`) | API | – |
| Doing each step (sees the screen) | fast model; **deep** model for research, writing, planning | API / ChatGPT plan | – |
| Answers in words | same | API / ChatGPT plan | – |

The fast and deep models stand in for each other when one is unavailable (usage limit, outage, missing key). With no
API key saved, the fast jobs go to the deep model.

**Local models.** Either model can run on your PC with [Ollama](https://ollama.com) or [LM Studio](https://lmstudio.ai).
In Settings, under *Local models*, Starfall lists the models a running server offers; pick one as the fast or deep
model. Change the address if the server is not on its default port. Steps look at the screen, so pick a vision model
(for example `qwen3-vl`). If the server is not running, requests go to the other model.

## 🔒 Privacy and safety

- **Audio stays on your PC.** Speech recognition and the voiceprint run locally. The audio of a sentence exists only in
  memory.
- **What goes to a model:** your request as text and, for tasks on screen, a screenshot, sent to the provider you chose.
  Starfall's own star and notes are never in those screenshots.
- **Local storage** in `state/` includes settings, your voiceprint, optional recordings and routines you explicitly save.
  Routine steps are plain text. Running a routine can send its instructions and screenshots to your configured model.
  Transcript logging is off by default. Set `"session_log": true` in `state/settings.json` only for tuning.
  Existing logs are left in place. Git ignores `state/`.
- **API keys** live in Windows Credential Manager (`Starfall/<KEY_NAME>`) and are given only to Starfall's workers.
- **Acting safely:**
  - Moving your mouse pauses Starfall, and Esc twice stops everything.
  - Sending, deleting, buying, posting and passwords ask first. This comes from fixed rules plus a risk score, so it
    is a strong guard, not a promise.
  - It doesn't ask for Enter in a search box or for your own exact "close this tab" command.
  - It runs only a Codex binary that nobody else can modify.

## 🛠️ Make it yours

| To add… | Edit | Checked by |
|---|---|---|
| A site ("open my dashboard") | `SITES` in [desktop/daily_commands.py](desktop/daily_commands.py) | `tests/test_smart_actions.py` |
| An app | [desktop/app_launcher.py](desktop/app_launcher.py) | `tests/test_smart_actions.py` |
| An instant command | [desktop/quick_commands.py](desktop/quick_commands.py) | `tests/test_interactivity.py` |
| A step recipe (a flow) | [desktop/knowledge/flows.md](desktop/knowledge/flows.md); no restart needed | `tests/test_smart_actions.py` |
| A word the recogniser gets wrong | [desktop/hearing_fix.py](desktop/hearing_fix.py) | the hearing benches |

The full list of extension points is in [docs/ARCHITECTURE.md § 7](docs/ARCHITECTURE.md#7-extension-points).

## 🩺 Troubleshooting

<details>
<summary><b>"Starfall is not set up yet"</b> when double-clicking Starfall.cmd</summary>

Run `powershell -ExecutionPolicy Bypass -File setup.ps1` in the Starfall folder. It stops with a clear message if
something is missing (uv or Python 3.12, a download, the .NET compiler); fix that and run it again.
</details>

<details>
<summary><b>"Install uv or Python 3.12 (with Tk)"</b></summary>

Install uv with `powershell -ExecutionPolicy Bypass -c "irm https://astral.sh/uv/install.ps1 | iex"`, open a new
terminal and run setup again. uv fetches Python 3.12 by itself.
</details>

<details>
<summary><b>It doesn't hear me, or hears the wrong microphone</b></summary>

Starfall listens on the microphone Windows is using now and follows changes within about 2 s; the note says
"Listening on …". Pick the microphone in Windows (Settings → System → Sound → Input) or pin one in Starfall's Settings.
If your voice is dropped as "not your voice", record again with `hearing\Record.cmd` on that microphone.
</details>

<details>
<summary><b>The star doesn't appear in my screenshots or screen recording</b></summary>

This is by design (see [See it work](#-see-it-work)). To record a demo with the overlay visible, start Starfall like
this. While it's on, the model's screenshots include the overlay too.

```powershell
$env:STARFALL_CAPTURE_OVERLAY = '1'; .\.venv\Scripts\pythonw.exe desktop\starfall.py
```
</details>

<details>
<summary><b>Ctrl + Space doesn't do anything</b></summary>

Another app has it. Starfall then registers Ctrl + Shift + Space instead; Ctrl + Shift + L and Ctrl + Alt + S also
work, and so does clicking the star.
</details>

<details>
<summary><b>"The native face did not build"</b> (or "skipped: Rust is not installed")</summary>

Starfall still works: it draws its star with Python. To get the native face, run `setup.ps1 -Rust` (installs Rust
for your user), or build it yourself from PowerShell:

```powershell
cd face; cargo build --release; copy target\release\starfall-face.exe ..\desktop\
```

Build from PowerShell or cmd, not Git Bash: Git Bash puts its own `link.exe` first on the PATH. The face uses the
GNU Rust toolchain pinned in `face/rust-toolchain.toml`, so Visual Studio is not needed.
</details>

<details>
<summary><b>It opened a new tab instead of using one I had, or tabs pile up</b></summary>

`open` a site (Amazon, YouTube, Gmail…) switches to a tab already showing that site's pages. A request done in
several steps opens at most one new tab and keeps to it: its next sites and searches load there. It never navigates
away from a tab you had open before, so a plan that starts while your own tab is in front opens one new tab. A page
inside a site ("LinkedIn notifications") opens as asked. If every step still opens a tab, the browser helper is from
before this change: run `setup.ps1` again (it rebuilds the helper), or `desktop\BuildBrowserControls.ps1`.
</details>

<details>
<summary><b>The browser helper did not build</b></summary>

[desktop/BuildBrowserControls.ps1](desktop/BuildBrowserControls.ps1) compiles it with the .NET Framework 4 compiler
that ships with Windows, `%WINDIR%\Microsoft.NET\Framework64\v4.0.30319\csc.exe`. Check that the file exists, run
that script on its own to see the compiler's message, then run setup again.
</details>

<details>
<summary><b>A step stopped with "the browser control changed or is covered"</b></summary>

The page moved between looking and acting, so nothing was sent; that is the safe outcome. Say the request again, or
keep the window in front and leave the mouse alone while it works.
</details>

## 📁 Project layout

| Path | What it is |
|---|---|
| `install.ps1`, `setup.ps1`, `Starfall.cmd`, `requirements.txt` | One-command installer, setup, launcher, Python requirements |
| `bin/starfall.cmd`, `tools/starfall.ps1` | The `starfall` command: start, stop, update, version, doctor, setup, uninstall |
| `VERSION`, `CHANGELOG.md`, `tools/package.ps1`, `installer/Starfall.iss`, `.github/workflows/release.yml` | Releases: the version, its notes, the zip and the installer, and the workflow that publishes them |
| `face/` | The native face in Rust (`starfall-face.exe`): the button, the star's states, notes, approvals and the glow at 60 fps; it starts the brain ([ARCHITECTURE.md § 9](docs/ARCHITECTURE.md#9-the-native-face-face-rust)) |
| `desktop/face_link.py` | The brain's side of the face: the same HUD interface, sent as JSON lines |
| `desktop/starfall.py` | The app: the star, the session, understanding, step plans, model routing, workers, settings |
| `desktop/hud.py`, `desktop/layered.py`, `desktop/glow.py` | The floating star and its note (click-through), the star artwork, the "in control" border |
| `desktop/hearing.py`, `desktop/hearing_fix.py` | Hearing worker (microphone → Silero VAD → voiceprint → Parakeet) and word fixes |
| `desktop/intent.py`, `session_router.py`, `live_voice.py` | Is it for Starfall? Act or answer? Which steps? |
| `desktop/worker.py`, `live_desktop.py`, `conversation.py` | Engine workers: doing steps on screen; answers and routing |
| `desktop/quick_commands.py`, `daily_commands.py`, `app_launcher.py` | Instant commands, known sites and apps, windows |
| `desktop/browser_controls.py`, `BrowserControls.cs` | Reads pages, tabs and window buttons through Windows UI Automation |
| `desktop/providers.py`, `windows_codex.py` | Model chain and API keys; the trusted Codex binary |
| `desktop/knowledge/` | The playbook and flows the planner reads before every step |
| `hearing/` | Voice recorder, benches (accuracy, noise, voiceprint), live session report |
| `tests/` | Unit tests, the full-flow UI check, and `live_task.py` for a real end-to-end run |
| `docs/` | [ARCHITECTURE.md](docs/ARCHITECTURE.md), the README's pictures and film (`docs/assets/`) and the script that makes the pictures (`docs/tools/`) |

**Installed size:** about 0.9 GB (1.4 GB with Codex). The repository itself is a few MB; `.venv` (~120 MB), the engine
in `runtime/` (86 MB) and the speech models in `hearing/models` (~660 MB) come from `setup.ps1`.

## 🧪 Tests

```powershell
runtime\PFiles64\Freefall\brain\python\python.exe tests\test_smart_actions.py      # and the other tests\test_*.py
.venv\Scripts\python.exe tests\check_simple_ui.py                                    # the whole app with fake workers
.venv\Scripts\python.exe tests\check_face.py                                         # the native face and its link
cd face; cargo test --release                                                          # the face's own tests
.venv\Scripts\python.exe tests\live_task.py "open MrBeast's channel on YouTube"      # a real run: moves your pointer
```

[TESTING.md](TESTING.md) covers the hearing benches on your own recordings, live session reports and the targets
every change is tuned against.

## 📦 Releasing a version

A pushed version tag builds and publishes the release on GitHub Actions
([release.yml](.github/workflows/release.yml)):

1. Set the new version in `VERSION` (for example `0.2.0`) and add a `## 0.2.0` section to `CHANGELOG.md`. That
   section becomes the release notes.
2. In this README, change the download links (in the header and under **Quick start**) from `0.1.0` to `0.2.0`.
   They name the version, because each file name contains it.
3. Commit the change, then run `git tag v0.2.0` and `git push origin main v0.2.0`.

The workflow then:

- checks that the tag matches `VERSION`;
- sets up the app the way a user's PC does (everything except the speech models);
- runs the unit tests;
- builds the package with `tools/package.ps1 -Installer`;
- publishes `Starfall-0.2.0-win-x64.zip`, `Starfall-0.2.0-Setup.exe` and `SHA256SUMS.txt` as the release.

From then on, `install.ps1` and `starfall update` install the new release.

To build the same package on your PC, run `powershell -ExecutionPolicy Bypass -File tools\package.ps1`. Add
`-Installer` if [Inno Setup](https://jrsoftware.org/isinfo.php) 6.3 or later is installed. The files go to `dist\`. To try an
install of the package without publishing it:

```powershell
$env:STARFALL_DIR = "$env:TEMP\starfall-try"; $env:STARFALL_PACKAGE = 'dist\Starfall-0.1.0-win-x64.zip'
powershell -ExecutionPolicy Bypass -File install.ps1
```

## 📚 Documentation

| Document | For |
|---|---|
| [STARFALL-GUIDE.md](STARFALL-GUIDE.md) | Using Starfall every day and how it thinks |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | Developers: processes, messages, command language, safety gate, logs, extension points |
| [TESTING.md](TESTING.md) | Unit tests, UI check, live runs, hearing benches, targets |
| [hearing/README.md](hearing/README.md) | Recording your voice and scoring speech engines |
| [PROVENANCE.md](PROVENANCE.md) | Every third-party component and model, with versions and licences |
| [docs/assets/README.md](docs/assets/README.md) | How the README's pictures and video were made, and how to remake them |

## Credits and licence

MIT, see [LICENSE](LICENSE). Built on [Freefall](https://github.com/walidboulanouar/freefall) (MIT) and
[sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx), with NVIDIA Parakeet, Silero VAD and WeSpeaker models. Sources,
versions and licences are in [PROVENANCE.md](PROVENANCE.md). The star artwork is drawn by Starfall's own code.
