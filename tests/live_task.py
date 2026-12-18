"""Run one spoken request through the whole real Starfall pipeline, live on this PC, and report what happened.

    python tests\\live_task.py "open MrBeast's channel on YouTube, go to his latest video and like it" [--deny]

Real routing model, real step plan, real desktop worker (the pointer moves and clicks), approvals answered the
way you would by voice ("yes", or "no" with --deny). Only the microphone is skipped: the request goes in as if
heard. Moving the mouse pauses the task, as always; Esc twice stops it. Starfall's own window must be closed first
(this script uses its own instance). Prints the timeline and saves a screenshot of the final screen.
"""
import ctypes
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'desktop'))
ctypes.windll.shcore.SetProcessDpiAwareness(1)
sys.stdout.reconfigure(encoding='utf-8')
from starfall import Starfall  # noqa: E402

request = next((a for a in sys.argv[1:] if not a.startswith('--')), None)
if not request:sys.exit(__doc__)
answer = 'no' if '--deny' in sys.argv else 'yes'
folder = Path(tempfile.mkdtemp(prefix='live-task-', dir=ROOT / 'state'))
settings = json.loads((ROOT / 'state/settings.json').read_text(encoding='utf-8'))
settings.update(all_allowed=True, session_log=True)
(folder / 'settings.json').write_text(json.dumps(settings), encoding='utf-8')

ui = Starfall(folder / 'settings.json')
ui.ensure_hearing = lambda: True          # no microphone: the request is fed in below
approvals = []


def pump(seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        ui.root.update()
        if ui.hud.approval and ui.confirmation_id and not approvals[-1:] == [ui.confirmation_id]:
            approvals.append(ui.confirmation_id)
            print(f'   approval asked: {" / ".join(ui.hud.card_text.splitlines()[1:3])} → saying “{answer}”', flush=True)
            ui.on_words(answer, .95, 'neural')
        time.sleep(.02)


print(f'request: “{request}”', flush=True)
ui.start_session(); pump(1.0)
started = time.monotonic()
ui.on_words(request, .95, 'neural')
seen_steps = set()
while time.monotonic() - started < 300:
    pump(.5)
    if ui.plan and ui.plan['index'] not in seen_steps:
        seen_steps.add(ui.plan['index'])
        print(f'   step {ui.plan["index"] + 1}/{len(ui.plan["steps"])}: {ui.plan["steps"][ui.plan["index"]]}', flush=True)
    idle = not ui.busy and not ui.plan and not ui.pending and not ui.queue and not ui.utterances and not ui.pending_intent
    if idle and time.monotonic() - started > 3:break
print(f'finished in {time.monotonic() - started:.0f} s; last result: {ui.last_status}', flush=True)
pump(1.5)
shot = folder / 'final-screen.png'
try:
    from PIL import ImageGrab
    ImageGrab.grab(all_screens=True).save(shot)
except Exception as exc:print('screenshot failed:', exc)
ui.end_session('test done'); ui.quit()
report = subprocess.run([sys.executable, str(ROOT / 'hearing/live_report.py'), '--log', str(folder / 'session-log.jsonl')],
                        capture_output=True, text=True, encoding='utf-8')
sys.stdout.reconfigure(encoding='utf-8')
print(report.stdout or report.stderr)
print(f'final screen: {shot}')
