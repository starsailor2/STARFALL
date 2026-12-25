"""Consent-scoped desktop capture and task lifetime for the warm Live worker."""
import asyncio
import ctypes
from ctypes import wintypes
import queue
import threading

from PIL import Image, ImageChops, ImageStat
from freefall.capture.displays import cursor_position, display_at, list_displays
from freefall.capture.gate import downscale, encode_jpeg
from freefall.capture.ring import FrameRing
from freefall.clock import SessionClock
from freefall.types import Frame


class LiveCapture:
    IDLE_FPS = 3
    ACTIVE_FPS = 10

    def __init__(self):
        self.clock = SessionClock()
        self.ring = FrameRing(4)
        self.allowed = False
        self.active = False
        self.fault = None
        self.generation = 0
        self.wake = threading.Event()
        self.quit = threading.Event()
        self.thread = None
        self.refresh = False
        self.on_error = None
        self.user = ctypes.windll.user32
        self.user.GetForegroundWindow.restype = wintypes.HWND
        self.user.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]

    def configure(self, allowed):
        if self.allowed == allowed:
            return
        self.allowed = allowed
        self.generation += 1
        self.ring = FrameRing(4)
        if allowed and self.thread is None:
            self.thread = threading.Thread(target=self.run, name='starfall-capture', daemon=True)
            self.thread.start()
        self.poke()

    def poke(self, *, fresh=False):
        if fresh:
            self.refresh = True
        self.wake.set()

    def ready(self, frame):
        return self.allowed and frame.meta.get('generation') == self.generation and self.clock.now() - (
            frame.meta.get('verified_t', frame.t)) < .85

    async def begin(self, on_error):
        if not self.allowed:
            raise RuntimeError('Turn on Screen in Live before working in an app.')
        self.active = True
        self.on_error = on_error
        start = self.clock.now()
        self.poke(fresh=True)
        try:
            frame = await self.ring.wait_for(
                lambda f: self.ready(f) and f.t >= start, timeout=2.5
            )
        except BaseException:
            self.end()
            raise
        if frame is None:
            self.end()
            raise RuntimeError('The shared screen did not produce a fresh image.')
        return frame

    def end(self):
        self.on_error = None
        self.active = False
        self.poke()

    async def close(self):
        self.configure(False)
        self.quit.set()
        self.poke()
        if self.thread:
            await asyncio.to_thread(self.thread.join, 2)

    def run(self):
        from mss import MSS
        with MSS() as backend:
            previous = None
            last_at = -1.0
            previous_context = None
            monitor_at = 0.0
            monitors = []
            while not self.quit.is_set():
                self.wake.clear()
                if not self.allowed:
                    previous = previous_context = None
                    self.wake.wait()
                    continue
                generation = self.generation
                ring = self.ring
                requested = self.refresh
                self.refresh = False
                t = self.clock.now()
                try:
                    if not monitors or t >= monitor_at:
                        monitors = list_displays()
                        monitor_at = t + 2
                    hwnd = self.user.GetForegroundWindow()
                    rect = wintypes.RECT()
                    point = ((rect.left+rect.right)/2, (rect.top+rect.bottom)/2) if (
                        hwnd and self.user.GetWindowRect(hwnd, ctypes.byref(rect))) else cursor_position()
                    display = display_at(*point, monitors) or monitors[0]
                    context = (generation, hwnd, display.display_id, display.x, display.y,
                               display.width_pt, display.height_pt)
                    shot = backend.grab(dict(left=int(display.x), top=int(display.y),
                                             width=int(display.width_pt), height=int(display.height_pt)))
                    raw = getattr(shot, 'raw', None)
                    image = downscale(Image.frombytes('RGB', shot.size,
                                      raw if raw is not None else shot.bgra, 'raw', 'BGRX'), 1280)
                    # A window switch during the grab invalidates the association
                    # between screenshot coordinates and the recorded foreground.
                    if hwnd != self.user.GetForegroundWindow():
                        self.wake.wait(.02)
                        continue
                    thumb = image.convert('L').resize((192, 120), Image.Resampling.BILINEAR)
                    if context != previous_context or previous is None:
                        score, changed = 255.0, True
                        changed_rect = None
                    else:
                        diff = ImageChops.difference(thumb, previous)
                        score = ImageStat.Stat(diff).mean[0]
                        bounds = diff.point(lambda value: 255 if value >= 12 else 0).getbbox()
                        if bounds:
                            x, y, x2, y2 = bounds
                            changed_rect = [round(x*image.width/192), round(y*image.height/120),
                                            round((x2-x)*image.width/192), round((y2-y)*image.height/120)]
                            local = ImageStat.Stat(diff.crop(bounds)).mean[0]
                            changed = score >= .9 or ((x2-x)*(y2-y) >= 24 and local >= 7)
                        else:
                            changed_rect, changed = [], False
                    if generation == self.generation and self.allowed:
                        if requested or changed or t-last_at >= .45:
                            meta = {'generation': generation, 'hwnd': hwnd, 'backend': 'starfall-live'}
                            if changed_rect is not None:
                                meta['changed_rect'] = changed_rect
                            frame = Frame(encode_jpeg(image), image.width, image.height, t,
                                          display=display, changed=changed, diff=round(score, 2), meta=meta)
                            # The ring for a revoked grant is detached; never publish
                            # material to the ring of a later grant.
                            if generation == self.generation and self.allowed:
                                ring.push(frame)
                                previous, previous_context, last_at = thumb, context, t
                        elif (frame := ring.newest()) is not None:
                            frame.meta['verified_t'] = t
                        self.fault = None
                except Exception as exc:
                    self.fault = str(exc)
                    if self.on_error and ring.newest() is not None:
                        self.on_error()
                    self.wake.wait(.25)
                    continue
                period = 1 / (self.ACTIVE_FPS if self.active else self.IDLE_FPS)
                self.wake.wait(max(0, period - (self.clock.now()-t)))


async def serve_desktop(source, run_task, emit, warm, close_clients):
    capture = LiveCapture()
    active = {}
    warming = None
    from browser_controls import BrowserBridge
    browser = BrowserBridge()

    async def run(request, request_id):
        emitted = False
        def event(kind, **data):
            nonlocal emitted
            if kind == 'result':
                emitted = True
            emit(kind, req=request_id, **data)
        try:
            await run_task(request, capture=capture, inbox=active['inbox'], emit=event, browser=browser)
        except asyncio.CancelledError:
            if not emitted:
                event('result', status='stopped', summary='Stopped. Held keys released.')
        except Exception as exc:
            if not emitted:
                event('result', status='error', summary=str(exc))
        finally:
            event('exited', code=0)

    async def cancel_active():
        task = active.get('job')
        if task is not None and not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    emit('desktop_ready', fps=[capture.IDLE_FPS, capture.ACTIVE_FPS])
    try:
        while True:
            message = await asyncio.to_thread(source.get)
            kind = message.get('type')
            if kind == 'shutdown':
                break
            if kind == 'start':
                capture.configure(message.get('screen') is True)
                if capture.allowed:await browser.warm()
                if warming is None or warming.done():
                    warming = asyncio.create_task(warm(message.get('provider', 'chatgpt:default')))
            elif kind == 'warm':  # you started talking: open the connection the next step will use
                if warming is None or warming.done():
                    warming = asyncio.create_task(warm(message.get('provider', 'chatgpt:default')))
            elif kind == 'screen':
                if message.get('enabled') is not True:
                    capture.configure(False)
                    await cancel_active()
                    await browser.close()
                else:
                    capture.configure(True)
            elif kind == 'run' and isinstance(message.get('req'), str):
                request_id = message['req']
                if active.get('job') and not active['job'].done():
                    emit('result', req=request_id, status='error', summary='The previous desktop task is still stopping.')
                    emit('exited', req=request_id, code=0)
                    continue
                active = dict(req=request_id, inbox=queue.Queue())
                active['job'] = asyncio.create_task(run(message, request_id))
            elif kind in ('stop', 'confirm') and message.get('req') == active.get('req'):
                if kind == 'stop':
                    await cancel_active()
                else:
                    active['inbox'].put(message)
    finally:
        await cancel_active()
        await capture.close()
        await browser.close()
        if warming is not None:
            warming.cancel()
            await asyncio.gather(warming, return_exceptions=True)
        await close_clients()
