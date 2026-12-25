"""Run one spoken request through the whole real Starfall pipeline, live on this PC, and report what happened.

    python tests\\live_task.py "open MrBeast's channel on YouTube, go to his latest video and like it" [--deny] [--tk]

Real routing model, real step plan, real desktop worker (the pointer moves and clicks), approvals answered the
way you would by voice ("yes", or "no" with --deny). Only the microphone is skipped: the request goes in as if
heard. Moving the mouse pauses the task, as always; Esc twice stops it. Starfall's own window must be closed first
(this script uses its own instance). Prints the timeline and saves a screenshot of the final screen.
"""
import ctypes
import json
from pathlib import Path
import queue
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

# The native face draws the star, the pointer's trail, aims, chips and answer cards (--tk: the Python star).
FACE = ROOT / 'desktop' / 'starfall-face.exe'
face, face_proc, sent = None, None, []
if '--tk' not in sys.argv and FACE.exists():
    from face_link import FaceLink
    face_proc = subprocess.Popen([str(FACE), '--pipe'], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
                                 encoding='utf-8', bufsize=1)
    face = FaceLink(queue.Queue(), inp=face_proc.stdout, out=face_proc.stdin).start()
    to_face = face.send
    face.send = lambda m: (sent.append(m), to_face(m))[1]  # what the face was told to show, for the summary
ui = Starfall(folder / 'settings.json', face=face)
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
quiet = 0
while time.monotonic() - started < 300:
    pump(.5)
    if ui.plan and (ui.plan['index'], ui.plan['steps'][ui.plan['index']]) not in seen_steps:
        seen_steps.add((ui.plan['index'], ui.plan['steps'][ui.plan['index']]))  # a replan shows its new steps too
        print(f'   step {ui.plan["index"] + 1}/{len(ui.plan["steps"])}: {ui.plan["steps"][ui.plan["index"]]}', flush=True)
    idle = not ui.busy and not ui.plan and not ui.pending and not ui.queue and not ui.utterances and not ui.pending_intent
    # Idle for 1.5 s in a row: a reading plan's answer starts a moment after its last step.
    quiet = quiet + 1 if idle and time.monotonic() - started > 3 else 0
    if quiet >= 3:break
print(f'finished in {time.monotonic() - started:.0f} s; last result: {ui.last_status}', flush=True)
print(f'note card: {getattr(ui.hud, "card_text", "")!r}', flush=True)
pump(1.5)
shot = folder / 'final-screen.png'
try:
    from PIL import ImageGrab
    ImageGrab.grab(all_screens=True).save(shot)
except Exception as exc:print('screenshot failed:', exc)
ui.end_session('test done'); ui.quit()
if face_proc:
    try:face_proc.wait(5)
    except subprocess.TimeoutExpired:subprocess.run(['taskkill', '/PID', str(face_proc.pid), '/T', '/F'], capture_output=True)
    kinds = [m.get('t') or m.get('type') for m in sent]
    print('face was shown: ' + ', '.join(f'{k} {kinds.count(k)}' for k in
          ('glide', 'aim', 'act', 'typing', 'draw', 'answer', 'pilot_end')), flush=True)
    for m in sent:
        if (m.get('t') or m.get('type')) == 'aim':print(f'   aim  {m.get("verb")} · {m.get("label")!r} at {m.get("at")}')
        if (m.get('t') or m.get('type')) == 'answer':print(f'   answer card at {m.get("at")}: {str(m.get("text"))[:70]!r}')
report = subprocess.run([sys.executable, str(ROOT / 'hearing/live_report.py'), '--log', str(folder / 'session-log.jsonl')],
                        capture_output=True, text=True, encoding='utf-8')
sys.stdout.reconfigure(encoding='utf-8')
print(report.stdout or report.stderr)
print(f'final screen: {shot}')
