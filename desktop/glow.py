"""The glow round the screen edges that shows Starfall has your mouse and keyboard.

When a session starts it blooms in from all four sides ("getting ready"), then settles to a soft glow that stays
while Starfall is in control, and fades out when the session ends. Four click-through layered windows, drawn once;
the animation only changes their opacity, so it costs almost nothing. Never in Starfall's screenshots.
Your own pointer stays as it is.
"""
import time

import layered

THICKNESS = 90          # how far the light reaches in from each edge (pixels)
STEADY = 105            # opacity (0..255) while Starfall is in control
BLOOM = ((0.0, 0), (.30, 255), (.55, 255), (1.15, STEADY))   # (seconds, opacity) when a session starts
FADE_S = .35


class ControlGlow:
    def __init__(self, root):
        self.root = root
        self.sides = {side: layered.LayeredWindow(root, click_through=True) for side in ('top', 'bottom', 'left', 'right')}
        self.frames = None
        self.alpha = 0
        self.animation = None   # (keyframes, started)
        self.timer = None

    def _layout(self):
        w, h, t = self.root.winfo_screenwidth(), self.root.winfo_screenheight(), THICKNESS
        if self.frames is None or self.frames['size'] != (w, h):
            self.frames = {'size': (w, h),
                           'top': (layered.Frame(layered.edge_strip(w, t, 'top')), 0, 0),
                           'bottom': (layered.Frame(layered.edge_strip(w, t, 'bottom')), 0, h - t),
                           'left': (layered.Frame(layered.edge_strip(h, t, 'left')), 0, 0),
                           'right': (layered.Frame(layered.edge_strip(h, t, 'right')), w - t, 0)}

    def _paint(self, alpha):
        self.alpha = alpha
        if alpha <= 0:
            for window in self.sides.values():window.hide()
            return
        for side, window in self.sides.items():
            frame, x, y = self.frames[side]
            window.show(frame, x, y, alpha)

    def _animate(self, keyframes):
        self.animation = (keyframes, time.monotonic())
        if self.timer is None:self._tick()

    def _tick(self):
        keyframes, started = self.animation
        t = time.monotonic() - started
        alpha = keyframes[-1][1]
        for (t0, a0), (t1, a1) in zip(keyframes, keyframes[1:]):
            if t0 <= t < t1:
                k = (t - t0) / (t1 - t0)
                alpha = a0 + (a1 - a0) * (k * k * (3 - 2 * k))
                break
        self._paint(int(alpha))
        if t < keyframes[-1][0]:self.timer = self.root.after(16, self._tick)
        else:self.timer = None

    def show(self):
        """Bloom in from all sides, then settle to the steady glow."""
        self._layout()
        if self.alpha >= STEADY:self._animate(((0.0, self.alpha), (.25, STEADY)))   # already on: no second bloom
        else:self._animate(BLOOM)

    def hide(self):
        if self.alpha <= 0 and self.timer is None:return
        self._animate(((0.0, self.alpha), (FADE_S, 0)))

    def close(self):
        if self.timer:self.root.after_cancel(self.timer); self.timer = None
        self._paint(0)
        if self.frames:
            for side in ('top', 'bottom', 'left', 'right'):self.frames[side][0].close()
            self.frames = None
