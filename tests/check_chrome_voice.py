"""One real spoken command, restricted to the local two-button Chrome fixture.

Run manually with Starfall closed. No simulated transcripts, logging or automatic approvals.
"""
import ctypes
import queue
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'desktop'))
from face_link import FaceLink
from live_voice import normalized
from starfall import Starfall

READY = 'Starfall voice check · Ready'
SUCCESS = 'Starfall voice check · Blue 1 · Gray 0'
COMMAND = 'freefall click the blue button'
user = ctypes.windll.user32
user.GetForegroundWindow.restype = ctypes.c_void_p


def title(hwnd):
    buf = ctypes.create_unicode_buffer(256)
    user.GetWindowTextW(hwnd, buf, len(buf))
    return buf.value


def report(*args):
    print(*args, flush=True)


class Trial(Starfall):
    heard = False
    target = 0
    glow_seen = False
    verified = False
    peak = 0

    def slog(self, *args, **kwargs):pass

    def handle(self, event):
        kind = event.get('type')
        if kind in ('ready','face_exited','face_ready','emergency_stop','toggle','hearing_exited'):
            report('Event', kind)
        if kind == 'face_menu' and event.get('item') != 'quit':return
        if kind == 'toggle':
            if self.session:self.quit()
            return
        if kind == 'ready':
            if not self.in_page():
                report('Focus the Chrome test page to start.')
            self.wait_for_page()
        if kind == 'listening':
            report('Listening', ascii(event.get('device')))
            self.root.after(1250, lambda: self.face.send({'t': 'probe'}))
        if kind == 'face_status':
            self.glow_seen = event.get('glow', 0) > 0
            report('Native glow', self.glow_seen)
        if kind == 'audio_level':self.peak = max(self.peak, event.get('level', 0))
        if kind == 'error':report('Error', ascii(event.get('message')))
        if kind == 'ignored':report('Ignored', event.get('why'))
        if kind == 'transcript':
            words = normalized(event.get('text', ''))
            if words in ('stop', 'stop listening', 'freefall stop', 'freefall stop listening'):
                self.quit(); return
            if self.heard or words != COMMAND or not self.in_page():
                report('No exact command on test page. No action.')
                self.hud.card_done('Try again. Say “Starfall, click the Blue button.”')
                self.settle(); return
            self.heard = True
            self.received = time.monotonic()
            report('Exact spoken command matched. Transcription ms', event.get('ms'))
            self.last_target = self.target
        if kind == 'browser_action':
            self.verified = event.get('verified')
            report('Browser verified', self.verified, 'ms after recognition', round(1000*(time.monotonic()-self.received)))
        if kind == 'result':
            report('Result', event.get('status'), ascii(event.get('summary',''))[:150])
            self.root.after(2000, self.quit)
        super().handle(event)
        if kind == 'transcript':self.stop_speech()
        if kind == 'emergency_stop':self.quit()

    def in_page(self):
        hwnd = user.GetForegroundWindow()
        if not hwnd or not title(hwnd).startswith(READY):return False
        if self.target and hwnd != self.target:return False
        self.last_target = hwnd
        if self.target_name() != 'chrome':return False
        self.target = hwnd
        return True

    def wait_for_page(self):
        if self.in_page():
            self.start_session()
            self.root.after(45000, self.quit)
        else:self.root.after(250, self.wait_for_page)

    def desktop_send(self, message):
        if message.get('type') == 'run':
            if not self.heard or normalized(message['text']) != 'click the blue button' or not self.in_page():
                return False
        return super().desktop_send(message)


if __name__ == '__main__':
    ctypes.windll.shcore.SetProcessDpiAwareness(1)
    proc = subprocess.Popen([str(ROOT/'desktop/starfall-face.exe'), '--pipe'], stdin=subprocess.PIPE,
                            stdout=subprocess.PIPE, text=True, encoding='utf-8', bufsize=1)
    try:
        link = FaceLink(queue.Queue(), inp=proc.stdout, out=proc.stdin).start()
        app = Trial(face=link)
        app.root.after(100000, app.quit)
        app.root.mainloop()
        clicked = bool(app.target and title(app.target).startswith(SUCCESS))
        report('Voice', app.heard, 'peak', app.peak, 'glow', app.glow_seen, 'Blue 1 Gray 0', clicked)
        sys.exit(0 if app.heard and app.glow_seen and clicked and app.verified else 1)
    finally:
        try:proc.stdin.close()
        except OSError:pass
        report('Overlay exit', proc.wait(timeout=5))
