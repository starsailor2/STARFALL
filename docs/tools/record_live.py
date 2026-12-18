"""Record the screen while one request runs through the real Starfall pipeline, with Starfall's overlay visible.

    .venv\\Scripts\\python.exe docs\\tools\\record_live.py "search for MrBeast on YouTube, open his channel and play his latest video" [out.mkv]

This moves your pointer and records your whole screen: close private windows first, keep Starfall itself closed (the
test runs its own copy) and leave the mouse and keyboard alone until it ends. It brings a Chrome window to the front,
starts ffmpeg (gdigrab, with the real mouse pointer), runs tests/live_task.py with STARFALL_CAPTURE_OVERLAY=1 so the
star and its notes are not hidden from capture, then stops ffmpeg. Blur anything private in the result before
publishing it (docs/assets/README.md shows the ffmpeg command used for live-run.mp4).
"""
import ctypes
from ctypes import wintypes
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[2]


def chrome_to_front():
    """Bring a visible Chrome window (a YouTube one if any) to the front, maximized."""
    u = ctypes.windll.user32
    found = []

    def each(hwnd, _):
        n = u.GetWindowTextLengthW(hwnd)
        if u.IsWindowVisible(hwnd) and n:
            title = ctypes.create_unicode_buffer(n + 1)
            u.GetWindowTextW(hwnd, title, n + 1)
            if title.value.endswith('Google Chrome'):found.append((hwnd, title.value))
        return True
    u.EnumWindows(ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)(each), 0)
    if not found:sys.exit('Open Chrome first.')
    hwnd = sorted(found, key=lambda f: 'YouTube' not in f[1])[0][0]
    u.keybd_event(0x12, 0, 0, 0); u.keybd_event(0x12, 0, 2, 0)   # lets this process take the foreground
    u.ShowWindow(hwnd, 3)
    u.SetForegroundWindow(hwnd)
    time.sleep(1.0)
    if u.GetForegroundWindow() != hwnd:sys.exit('Chrome did not come to the front.')


if __name__ == '__main__':
    args = [a for a in sys.argv[1:]]
    if not args:sys.exit(__doc__)
    request, out = args[0], Path(args[1] if len(args) > 1 else ROOT / 'state' / 'live-recording.mkv')
    ffmpeg = shutil.which('ffmpeg') or sys.exit('ffmpeg is not on PATH.')
    chrome_to_front()
    recorder = subprocess.Popen([ffmpeg, '-y', '-loglevel', 'error', '-f', 'gdigrab', '-framerate', '15', '-draw_mouse', '1',
                                 '-i', 'desktop', '-c:v', 'libx264', '-preset', 'ultrafast', '-crf', '24', '-pix_fmt',
                                 'yuv420p', str(out)], stdin=subprocess.PIPE)
    time.sleep(2)
    env = dict(os.environ, STARFALL_CAPTURE_OVERLAY='1', PYTHONIOENCODING='utf-8')
    try:
        subprocess.run([str(ROOT / '.venv/Scripts/python.exe'), str(ROOT / 'tests/live_task.py'), request], cwd=ROOT, env=env,
                       timeout=360)
    finally:
        time.sleep(3)
        recorder.communicate(b'q', timeout=30)   # ffmpeg's own "stop", so the file is finished properly
    print('recording:', out)
