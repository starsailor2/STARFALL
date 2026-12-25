# Testing and tuning

Every change is checked the same way, then tried live, then tuned from what the live session measured.

## 1. Automatic checks (about 2 minutes, nothing moves on screen)
```
runtime\PFiles64\Freefall\brain\python\python.exe tests\test_smart_actions.py   (and the other tests\test_*.py)
.venv\Scripts\python.exe tests\check_simple_ui.py [screenshot folder]             the whole app, without workers or a microphone
.venv\Scripts\python.exe tests\check_memory_ui.py                               teaching, review, replay and stopping
```
`test_*.py` run on the engine's Python (they import Freefall). `check_simple_ui.py` drives the real app with fake
workers: the star, the one-time Allow, instant commands, fast/deep model routing, step plans, retries, what steps found passed on, replans and their limit, reading plans that end with an answer, approvals by
voice, corrections and queued requests while busy, and that nothing is kept.

## 1b. The native face (about 30 s; the star, a note, a card and the glow show for a few seconds)
```
cd face; cargo test --release; cd ..                                            the artwork and layout
.venv\Scripts\python.exe tests\check_face.py                                    the brain with a fake face, the real face with a scripted brain, the pipes
.\face\target\release\starfall-face.exe --render state\face-render              every piece of artwork as PNG files, and ms per frame
```

## 2. A real task, end to end (moves your pointer: leave the mouse alone)
For a restricted spoken check, exit Starfall, open `tests/voice-click.html` in Chrome, run
`.venv\Scripts\python.exe tests\check_chrome_voice.py` and focus the test page. When the star says Listening,
say “Starfall, click the Blue button.” The check requires a matching transcript, native glow, verified activation
and a page count of Blue 1 and Gray 0. The test closes its own session.

Close Starfall first (this uses its own copy), then:
```
.venv\Scripts\python.exe tests\live_task.py "open MrBeast's channel on YouTube, go to his latest video and like it"
```
The real model plans it, the real worker does it on your screen, approvals are answered "yes" (`--deny` for "no").
It prints the plan, every command and the timings, and saves a screenshot of the final screen.

## 3. Hearing on your recordings (5–20 minutes, slower when memory is tight)
Record yourself once with `hearing\Record.cmd` (41 lines, about 10 minutes), then:
```
hearing\Bench.cmd --fix                                      accuracy and speed per engine (needs setup.ps1 -BenchModels)
.venv\Scripts\python.exe hearing\noise_bench.py              the live pipeline with fan, hiss and other voices
.venv\Scripts\python.exe hearing\voiceprint_bench.py         you versus other speakers, clean and noisy
```
The benches use Windows' own voices as "other people" (made once in `state\hearing\tts-set`); add WAVs of real
speakers in `hearing\impostors\<set>\` for a stronger test. New microphone? Record again, delete
`state\hearing\voiceprint.npy` (rebuilt from the newest recording at start) and run the benches.

## 4. Live session report
To opt in, set `"session_log": true` in `state/settings.json` and restart. Use Starfall for a few minutes, then run
```
.venv\Scripts\python.exe hearing\live_report.py [--last N]
```
It lists what it heard (and how it was first heard), seconds after you stopped, the microphone, your voice score,
the room's SNR, sentences dropped as not your voice, each plan, step, command, approval and how long tasks took.
The log is local (`state\session-log.jsonl`, capped at 2 MB); `"session_log": false` in `state\settings.json` turns
it off.

## 5. Targets
| What | Target |
|---|---|
| Short commands heard exactly | every one in the live report |
| Words ready after you stop | ≤ 1.0 s |
| Words → task started | ≤ 0.2 s for known commands, ≤ 3 s when the model plans |
| Your voice dropped as "not your voice" | 0 |
| Other people acted on | 0 |
| Said while it works | waits in "Next: …" unless it is a correction or "stop" |
