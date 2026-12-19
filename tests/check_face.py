"""Starfall's native face (face/, starfall-face.exe) and the brain's side of it (desktop/face_link.py).

    .venv\\Scripts\\python.exe tests\\check_face.py

1. The brain in face mode: the real app with a fake face that records what it is told (no windows).
2. The real face in --pipe mode: this script plays the brain, sends what to show and reads the face's status
   (the star, note, approval card and glow appear on screen for a few seconds; nothing moves the mouse).
"""
import json
from pathlib import Path
import queue
import subprocess
import sys
import tempfile
import threading
import time
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'desktop'))
FACE = ROOT / 'desktop' / 'starfall-face.exe'
results = {}


def check(name, ok, detail=''):results[name] = 'passed' if ok else f'FAILED {detail}'


# ---- 1. the brain in face mode -------------------------------------------------------------------
class FakeFace:
    def __init__(self):self.events = queue.Queue(); self.sent = []
    def send(self, message):self.sent.append(message); return True
    def of(self, kind):return [m for m in self.sent if m.get('t') == kind]


def brain():
    import ctypes
    ctypes.windll.shcore.SetProcessDpiAwareness(1)
    from starfall import Starfall
    face = FakeFace()
    with tempfile.TemporaryDirectory(prefix='starfall-face-', dir=ROOT / 'state') as folder:
        settings = Path(folder) / 'settings.json'
        settings.write_text(json.dumps({'all_allowed': True}), encoding='utf-8')
        ui = Starfall(settings, face=face)
        desktop, heard = [], []
        ui.ensure_chat_worker = ui.ensure_desktop_worker = ui.ensure_hearing = lambda: True
        ui.write = lambda proc, m: heard.append(m) or True
        ui.chat_send = lambda m: True
        ui.desktop_send = lambda m: desktop.append(m) or True
        def pump(seconds):
            end = time.monotonic() + seconds
            while time.monotonic() < end:ui.root.update(); time.sleep(.01)
        try:
            check('no_tk_star_in_face_mode', not hasattr(ui, 'star_window') and type(ui.hud).__name__ == 'RemoteHud')
            ui.handle({'type': 'toggle'}); pump(.1)
            check('click_opens_from_the_button', {'t': 'open', 'from_button': True} in face.sent, face.sent[:4])
            check('glow_blooms', {'t': 'glow', 'on': True} in face.sent)
            check('button_lights_up', {'t': 'button', 'state': 'listening'} in face.sent)
            check('getting_ready_first', face.of('state') and face.of('state')[0]['state'] == 'ready', face.of('state'))
            ui.handle({'type': 'ready', 'ms': 1, 'voiceprint': False}); pump(1.0)
            check('then_listening', ui.hud.state == 'listening' and face.of('state')[-1]['state'] == 'listening')
            ui.handle({'type': 'speaking', 'on': True}); ui.handle({'type': 'audio_level', 'level': 70})
            check('hearing_and_voice_level', face.of('state')[-1]['state'] == 'hearing' and face.of('level'))
            ui.handle({'type': 'speaking', 'on': False})
            check('thinking_when_you_stop', face.of('state')[-1]['state'] == 'thinking')
            ui.handle({'type': 'transcript', 'text': 'Starfall, open YouTube.', 'confidence': .95})
            check('task_runs', desktop and desktop[-1].get('mode') == 'drive', desktop[-1:])
            check('note_shows_what_happens', face.of('note'), face.sent[-5:])
            ui.handle({'type': 'command', '_run_id': ui.run_id, 'line': 'open "youtube"'})
            check('working_while_acting', face.of('state')[-1]['state'] == 'working')
            ui.handle({'type': 'confirm', '_run_id': ui.run_id, 'id': 'c1', 'summary': 'press return',
                       'reason': 'the focused element is unknown'})
            ask = face.of('ask')[-1] if face.of('ask') else {}
            check('approval_card_in_the_face', ask.get('summary') == 'press return' and ui.hud.approval, ask)
            ui.handle({'type': 'face_answer', 'id': ask.get('id'), 'value': True})
            confirm = [m for m in desktop if m.get('type') == 'confirm']
            check('allow_clicked_in_the_face_continues', confirm and confirm[-1]['approved'] is True and not ui.hud.approval, confirm)
            ui.handle({'type': 'result', '_run_id': ui.run_id, 'status': 'done', 'summary': 'Opened YouTube'})
            ui.handle({'type': 'exited', '_run_id': ui.run_id}); pump(.1)
            check('done_back_to_listening', face.of('state')[-1]['state'] == 'listening' and 'Opened YouTube' in face.of('note')[-1]['text'])
            ui.handle({'type': 'toggle'}); ui.last_toggle = 0; pump(.1)
            check('click_again_closes', face.of('close') and {'t': 'glow', 'on': False} in face.sent and not ui.session)
        finally:
            try:ui.quit()
            except Exception:pass
        check('quit_tells_the_face', {'t': 'quit'} in face.sent)


# ---- 2. the real face -----------------------------------------------------------------------------
def face():
    if not FACE.exists():
        check('face_exe_built', False, f'{FACE} is missing: setup.ps1 builds it (needs Rust)'); return
    proc = subprocess.Popen([str(FACE), '--pipe'], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
                            encoding='utf-8', bufsize=1)
    replies = queue.Queue()
    threading.Thread(target=lambda: [replies.put(json.loads(l)) for l in proc.stdout if l.strip()], daemon=True).start()
    send = lambda m: (proc.stdin.write(json.dumps(m) + '\n'), proc.stdin.flush())
    def status():
        send({'t': 'probe'})
        end = time.monotonic() + 3
        while time.monotonic() < end:
            try:reply = replies.get(timeout=.2)
            except queue.Empty:continue
            if reply.get('type') == 'face_status':return reply
        return {}
    try:
        first = replies.get(timeout=5)
        check('face_says_ready', first.get('type') == 'face_ready', first)
        idle = status()
        check('only_the_button_at_start', idle.get('open') is False and idle.get('button'), idle)
        send({'t': 'button', 'state': 'listening'}); send({'t': 'glow', 'on': True})
        send({'t': 'open', 'from_button': True}); send({'t': 'state', 'state': 'ready', 'step': None})
        time.sleep(.3)
        flying = status()
        time.sleep(1.2)
        landed = status()
        check('star_flies_out_of_the_button', flying.get('star') != landed.get('star') and landed.get('open'), (flying, landed))
        check('glow_settles_to_steady', 90 <= landed.get('glow', 0) <= 120, landed.get('glow'))
        check('animates_at_screen_refresh', landed.get('fps', 0) >= 45, landed.get('fps'))
        for state in ('listening', 'hearing', 'thinking'):
            send({'t': 'state', 'state': state, 'step': None})
            check(f'state_{state}', status().get('state') == state)
        send({'t': 'state', 'state': 'working', 'step': '2/4'})
        working = status()
        check('working_with_step', working.get('state') == 'working' and working.get('step') == '2/4', working)
        send({'t': 'note', 'text': 'Step 2/4 · Click YouTube\'s search box', 'seconds': 0.6, 'error': False, 'hold': False})
        check('note_shown', 'search box' in (status().get('note') or ''))
        time.sleep(1.6)
        check('note_fades_when_read', status().get('note') is None)
        send({'t': 'ask', 'id': 7, 'title': 'Allow this action?', 'summary': 'press return', 'reason': 'test',
              'voice': True, 'timeout_s': 0.8})
        check('approval_card_open', status().get('ask') == 7)
        answer = None
        end = time.monotonic() + 3
        while time.monotonic() < end and answer is None:
            try:reply = replies.get(timeout=.2)
            except queue.Empty:continue
            if reply.get('type') == 'face_answer':answer = reply
        check('unanswered_approval_says_no', answer == {'type': 'face_answer', 'id': 7, 'value': False}, answer)
        send({'t': 'close'}); send({'t': 'glow', 'on': False}); time.sleep(.6)
        closed = status()
        check('close_and_glow_fades', closed.get('open') is False and closed.get('glow') == 0, closed)
        send({'t': 'quit'})
        check('quits_when_told', proc.wait(timeout=5) == 0)
    finally:
        if proc.poll() is None:proc.kill()


def link():
    """The brain's pipes: messages both ways over stdin/stdout, and a stray print() never reaches the face."""
    code = ("import queue,sys;sys.path.insert(0,r'%s');from face_link import FaceLink;"
            "q=queue.Queue();f=FaceLink(q).start();print('a stray print');f.send({'t':'hello'});"
            "item=q.get(timeout=5);f.send({'t':'echo','got':item});q.get(timeout=5)") % (ROOT / 'desktop')
    proc = subprocess.Popen([sys.executable, '-c', code], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.DEVNULL, text=True, encoding='utf-8', bufsize=1)
    try:
        first = json.loads(proc.stdout.readline())
        proc.stdin.write(json.dumps({'type': 'toggle', 'text': 'Step 2/4 · “quotes”'}) + '\n'); proc.stdin.flush()
        echo = json.loads(proc.stdout.readline())
        check('link_sends_and_keeps_prints_out', first == {'t': 'hello'}, first)
        check('link_reads_utf8_from_the_face', echo.get('got', {}).get('text') == 'Step 2/4 · “quotes”', echo)
        proc.stdin.close()
        check('link_ends_when_the_face_closes', proc.wait(timeout=5) == 0)
    finally:
        if proc.poll() is None:proc.kill()


if __name__ == '__main__':
    link()
    brain()
    face()
    for name, state in results.items():print(f'{state:>8}  {name}')
    sys.exit(0 if all(v == 'passed' for v in results.values()) else 1)
