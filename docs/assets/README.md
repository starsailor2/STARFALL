# The README's pictures and video

Each picture is made from real Starfall output. Nothing is a mock-up of a feature that doesn't exist.

| File | What it is | Made from |
|---|---|---|
| `live-run.mp4`, `live-run.gif`, `live/*.jpg` | **A real screen recording** of `tests/live_task.py` doing "search for MrBeast on YouTube, open his channel and play his latest video" (4 steps, 113 s), with Starfall's star and notes captured live (`STARFALL_CAPTURE_OVERLAY=1`). The GIF is 4× speed; the stills are frames of the recording. Only trimming (the new-tab page at the start) and blurring were done | [record_live.py](../tools/record_live.py) + ffmpeg (below) |
| `banner.png`, `star-states.gif` | The star in each state | Starfall's own artwork code, [desktop/layered.py](../../desktop/layered.py) |
| `screens/base/*.png` | The final screens of real `tests/live_task.py` runs, with tab titles, profile pictures, subscriptions and feed topics blurred | `state/live-task-*/final-screen.png` via [redact_screens.py](../tools/redact_screens.py) |
| `ui-moments.png` | Permission card, listening note, a step, an approval. The texts are the app's own strings; the approval ("press return / the focused element is unknown") is a real one from a run's log | make_assets.py |
| `demo.mp4`, `demo-poster.jpg` | The 5-step run `state/live-task-pgsnee3b`, replayed at its own pace from its plan, step results and click points, over the real screens of three runs of the same request (the Like screen is its own) | [make_assets.py](../tools/make_assets.py) + ffmpeg |
| `live-session.png` | An excerpt of `hearing/live_report.py` on a real session; lines are selected, not edited (`data/live-report-excerpt.txt`) | `state/session-log.jsonl` |
| `hearing-bench.png` | `hearing/noise_bench.py` and `bench.py` results on the author's 41 recorded lines | `state/hearing/recordings/*/noise-report.json`, `report.json` |
| `icons/*.svg` | Feature icons, drawn for this README | hand-written SVG |

## Why the overlay is drawn back in (pictures other than the live recording)

Starfall excludes its windows from screen capture (`SetWindowDisplayAffinity(WDA_EXCLUDEFROMCAPTURE)` in
[hud.py](../../desktop/hud.py) and [layered.py](../../desktop/layered.py)), so the model never sees its own star or
note. This means no screenshot and no screen recorder shows them. The scripts draw them back as follows:

- `layered.companion` draws the star;
- `hud.chip_image` and hud's colours, fonts and sizes draw the note and the cards;
- the positions come from `Hud.move_near` and `Hud.beside`;
- the pointer (also absent from screenshots) goes at the click points in the run's log.

The demo's narration and plan panel are labelled as a replay and styled apart from Starfall's own overlay. The
channel page between steps 3 and 5 has no saved screen, so the video cross-fades over it.

## How the live recording was made

`docs\tools\record_live.py "<request>"` recorded the screen (gdigrab, 15 fps, real pointer) while the request ran with
the overlay visible. The raw file was then trimmed and blurred: tab titles and the avatars for the whole video, the
subscriptions list until the watch page, and the home feed's topic chips while the home page was on screen.

```bash
B="boxblur=luma_radius=10:luma_power=3:chroma_radius=5:chroma_power=3"
ffmpeg -ss 15.5 -to 134 -i live-raw.mkv -filter_complex "[0:v]split=5[base][a][b][c][d];\
[a]crop=1595:50:0:0,$B[ta];[b]crop=214:300:14:466,$B[sb];[c]crop=1635:46:255:168,$B[ch];[d]crop=68:108:1822:56,$B[av];\
[base][ta]overlay=0:0[v1];[v1][sb]overlay=14:466:enable='lt(t,98.5)'[v2];\
[v2][ch]overlay=255:168:enable='lt(t,21.5)'[v3];[v3][av]overlay=1822:56[v]" -map "[v]" -crf 18 live-redacted.mp4
```

The times and boxes fit that one 1920×1080 recording; check new recordings frame by frame before publishing.

## Remake them

```powershell
.venv\Scripts\python.exe docs\tools\redact_screens.py     # only after new live runs; check the blur by eye
.venv\Scripts\python.exe docs\tools\make_assets.py        # all pictures, the video and the GIF (needs ffmpeg)
```
