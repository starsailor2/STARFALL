# The README's pictures and film

Every piece of Starfall in these pictures is drawn by Starfall's own artwork code. Nothing shows a feature that
doesn't exist.

| File | What it is | Made from |
|---|---|---|
| `starfall-film.gif` | A 60-second animated film made in code (Tailwind CSS + Three.js), rendered frame by frame; an illustration with example data, not a screen recording. The star is the face's own render; the chips and cards follow its artwork | rendered outside the repository |
| `banner.png` | The floating star (listening, at the top of its breath) with the name and the four promises | the face's star at 8× (`star-listening-0@8x.png`), [make_assets.py](../tools/make_assets.py) |
| `star-states.gif` | The floating star's six states with their real labels (Getting ready, Listening, Hearing you, Thinking, Working, Paused), animated through four frames of one 0.84 s breath, and the button's three states | the face's 2× renders (`presence-*@2x.png`, `button-*@2x.png`) |
| `ui-moments.png` | Five things the face draws during a task, at their real size: the step checklist, the target brackets with the "Click · Search box" chip, the typing chip, an answer card with a price table, and the approval card. The page behind the pointer, the plan and the prices are examples from `render.rs`; the approval ("press return / the focused element is unknown") is a real one from a run's log | `steps.png`, `pilot-aim.png`, `pilot-typing.png`, `pilot-answer-card.png`, `card.png` |
| `step-checklist.png` | The step checklist alone (used by [STARFALL-GUIDE.md](../../STARFALL-GUIDE.md)) | `steps.png`, copied as is |
| `live-session.png` | An excerpt of `hearing/live_report.py` on a real session; lines are selected, not edited (`data/live-report-excerpt.txt`) | `state/session-log.jsonl` |
| `hearing-bench.png` | `hearing/noise_bench.py` and `bench.py` results on the author's 41 recorded lines | `state/hearing/recordings/*/noise-report.json`, `report.json` |
| `icons/*.svg` | Feature icons, drawn for this README | hand-written SVG |

## Why the pictures are composed, not screenshots

Starfall's windows are excluded from screen capture (`SetWindowDisplayAffinity(WDA_EXCLUDEFROMCAPTURE)` in
[face/src/win.rs](../../face/src/win.rs)), so the model never sees its own star, notes or cards, and no screenshot
or screen recorder shows them either. Instead, the native face draws every piece of its artwork to PNG files:

```powershell
desktop\starfall-face.exe --render <folder>
```

[face/src/render.rs](../../face/src/render.rs) draws with the same functions the running face uses
([art.rs](../../face/src/art.rs), [ink.rs](../../face/src/ink.rs)). Its `@2x` and `@8x` files are the same drawings at
two and eight times the size (`presence_star_at`, `label_pill_at`, `button_at`; on screen the factor is 1).
[make_assets.py](../tools/make_assets.py) only lays those files out on a dark backdrop in the face's palette. The
light "web page" behind the pilot pictures and the black pointer are drawn by `render.rs` for these pictures only:
Starfall never draws a pointer.

## Remake them

```powershell
.venv\Scripts\python.exe docs\tools\make_assets.py                       # the pictures
.venv\Scripts\python.exe docs\tools\make_assets.py --face path\to\starfall-face.exe
```

The script uses the newer of `face\target\release\starfall-face.exe` and `desktop\starfall-face.exe` (or `--face`).
If it says the face draws no `@2x` artwork, rebuild it: `cargo build --release` in `face\`, from PowerShell.
