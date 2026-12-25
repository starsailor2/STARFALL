"""Smooth on-screen shapes: windows drawn from an anti-aliased image with real transparency
(Windows layered windows), so edges are clean on any background. Used for the star and the
ring that shows where Starfall clicks. Images are drawn once and reused, so showing them costs no CPU.
"""
import ctypes
from ctypes import wintypes
import math
import tkinter as tk

from PIL import Image, ImageChops, ImageDraw, ImageFilter

SCALE = 4  # draw at 4x, then shrink: smooth edges
GWL_EXSTYLE = -20
LAYERED, TRANSPARENT, TOOLWINDOW, NOACTIVATE, TOPMOST = 0x80000, 0x20, 0x80, 0x08000000, 0x8
_u = ctypes.windll.user32
_g = ctypes.windll.gdi32


class BitmapHeader(ctypes.Structure):
    _fields_ = [('size', wintypes.DWORD), ('width', wintypes.LONG), ('height', wintypes.LONG),
                ('planes', wintypes.WORD), ('bits', wintypes.WORD), ('compression', wintypes.DWORD),
                ('image_size', wintypes.DWORD), ('x_pixels', wintypes.LONG), ('y_pixels', wintypes.LONG),
                ('colors', wintypes.DWORD), ('important_colors', wintypes.DWORD)]


class Blend(ctypes.Structure):
    _fields_ = [('operation', ctypes.c_byte), ('flags', ctypes.c_byte), ('opacity', ctypes.c_ubyte),
                ('alpha_format', ctypes.c_byte)]


_u.GetWindowLongPtrW.restype = ctypes.c_ssize_t
_u.SetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t]
_u.GetParent.restype = wintypes.HWND
_u.UpdateLayeredWindow.argtypes = [wintypes.HWND, wintypes.HDC, ctypes.POINTER(wintypes.POINT), ctypes.POINTER(wintypes.SIZE),
                                   wintypes.HDC, ctypes.POINTER(wintypes.POINT), wintypes.COLORREF,
                                   ctypes.POINTER(Blend), wintypes.DWORD]
_g.CreateCompatibleDC.argtypes = [wintypes.HDC]; _g.CreateCompatibleDC.restype = wintypes.HDC
_g.CreateDIBSection.argtypes = [wintypes.HDC, ctypes.POINTER(BitmapHeader), wintypes.UINT,
                                ctypes.POINTER(ctypes.c_void_p), wintypes.HANDLE, wintypes.DWORD]
_g.CreateDIBSection.restype = wintypes.HBITMAP
_g.SelectObject.argtypes = [wintypes.HDC, wintypes.HGDIOBJ]; _g.SelectObject.restype = wintypes.HGDIOBJ
_g.DeleteObject.argtypes = [wintypes.HGDIOBJ]; _g.DeleteDC.argtypes = [wintypes.HDC]


class Frame:
    """One image ready for the screen: premultiplied BGRA in a GDI bitmap, made once."""
    def __init__(self, image):
        image = image.convert('RGBA')
        self.width, self.height = image.size
        r, g, b, a = image.split()
        # Windows wants premultiplied colour: colour * alpha / 255
        data = Image.merge('RGBA', [ImageChops.multiply(c, a) for c in (r, g, b)] + [a]).tobytes('raw', 'BGRA')
        self.dc = _g.CreateCompatibleDC(None)
        bits = ctypes.c_void_p()
        header = BitmapHeader(ctypes.sizeof(BitmapHeader), self.width, -self.height, 1, 32, 0, 0, 0, 0, 0, 0)
        self.bitmap = _g.CreateDIBSection(self.dc, ctypes.byref(header), 0, ctypes.byref(bits), None, 0)
        ctypes.memmove(bits, bytes(data), len(data))
        self.previous = _g.SelectObject(self.dc, self.bitmap)

    def close(self):
        if self.dc:
            _g.SelectObject(self.dc, self.previous); _g.DeleteObject(self.bitmap); _g.DeleteDC(self.dc)
            self.dc = None


class LayeredWindow:
    """A topmost window that never takes focus and shows a Frame with per-pixel transparency."""
    def __init__(self, root, click_through=False):
        self.window = tk.Toplevel(root)
        self.window.withdraw()
        self.window.overrideredirect(True)
        self.window.attributes('-topmost', True)
        self.click_through = click_through
        self.hwnd = None
        self.frame = None
        self.position = (0, 0)

    def _prepare(self):
        self.window.deiconify()
        self.window.update_idletasks()
        self.hwnd = _u.GetParent(self.window.winfo_id()) or self.window.winfo_id()
        flags = _u.GetWindowLongPtrW(self.hwnd, GWL_EXSTYLE) | LAYERED | TOOLWINDOW | NOACTIVATE
        if self.click_through:flags |= TRANSPARENT
        _u.SetWindowLongPtrW(self.hwnd, GWL_EXSTYLE, flags)
        import os
        if os.environ.get('STARFALL_CAPTURE_OVERLAY') != '1':  # design review screenshots only
            try:_u.SetWindowDisplayAffinity(self.hwnd, 0x11)  # never in Starfall's own screenshots
            except (OSError, AttributeError):pass

    def show(self, frame, x, y, alpha=255):
        """Show `frame` at (x, y); alpha (0..255) fades the whole window without redrawing it."""
        if self.hwnd is None:self._prepare()
        elif self.window.state() == 'withdrawn':self.window.deiconify()
        self.frame, self.position = frame, (int(x), int(y))
        self.window.geometry(f'{frame.width}x{frame.height}+{int(x)}+{int(y)}')
        point, size, source = wintypes.POINT(int(x), int(y)), wintypes.SIZE(frame.width, frame.height), wintypes.POINT(0, 0)
        _u.UpdateLayeredWindow(self.hwnd, None, ctypes.byref(point), ctypes.byref(size), frame.dc,
                               ctypes.byref(source), 0, ctypes.byref(Blend(0, 0, max(0, min(255, int(alpha))), 1)), 2)

    def move(self, x, y):
        if self.frame:self.show(self.frame, x, y)

    def hide(self):
        self.window.withdraw()


# ---- artwork -------------------------------------------------------------------------------
ACCENT = (244, 180, 126)
DEEP = (233, 141, 84)


def _sparkle(draw, cx, cy, outer, fill, sharpness=3.2, angle=0.0):
    """A four-pointed sparkle (✦): concave sides meeting at sharp points (an astroid curve), optionally turned."""
    points = []
    ca, sa = math.cos(angle), math.sin(angle)
    for i in range(160):
        t = 2 * math.pi * i / 160
        c, s = math.cos(t), math.sin(t)
        x, y = outer * math.copysign(abs(c) ** sharpness, c), outer * math.copysign(abs(s) ** sharpness, s)
        points.append((cx + x * ca - y * sa, cy + x * sa + y * ca))
    draw.polygon(points, fill=fill)


def star(state='idle', hover=False, size=58):
    """The Starfall button. state: idle (dark), listening (warm ring), working (full warm ring)."""
    if state == 'standby':
        image = star('idle', hover, size)
        draw = ImageDraw.Draw(image)
        draw.ellipse((42, 42, 66, 66), fill='#8ae6c4', outline='#17171b', width=2)
        draw.rounded_rectangle((52, 47, 56, 55), 2, fill='#17171b')
        draw.arc((49, 48, 59, 58), 0, 180, fill='#17171b', width=2)
        draw.line((54, 58, 54, 61), fill='#17171b', width=2)
        return image
    S = size * SCALE
    pad = 6 * SCALE  # room for the soft shadow
    image = Image.new('RGBA', (S + 2 * pad, S + 2 * pad), (0, 0, 0, 0))
    shadow = Image.new('RGBA', image.size, (0, 0, 0, 0))
    ImageDraw.Draw(shadow).ellipse((pad, pad + 2 * SCALE, pad + S, pad + S + 2 * SCALE), fill=(0, 0, 0, 120))
    image = Image.alpha_composite(image, shadow.filter(ImageFilter.GaussianBlur(4 * SCALE)))
    draw = ImageDraw.Draw(image)
    body = (24, 24, 30, 255) if not hover else (34, 34, 42, 255)
    draw.ellipse((pad, pad, pad + S, pad + S), fill=body, outline=(255, 255, 255, 30), width=SCALE)
    c = pad + S / 2
    if state != 'idle':  # a ring that says "I am listening" / "I am working"
        ring = 3 * SCALE
        colour = ACCENT + (255,) if state == 'listening' else DEEP + (255,)
        draw.ellipse((pad + ring / 2, pad + ring / 2, pad + S - ring / 2, pad + S - ring / 2), outline=colour, width=ring)
    glow = Image.new('RGBA', image.size, (0, 0, 0, 0))
    _sparkle(ImageDraw.Draw(glow), c, c, S * .33, ACCENT + (170 if state != 'idle' else 110,), 2.6)
    image = Image.alpha_composite(image, glow.filter(ImageFilter.GaussianBlur(3 * SCALE)))
    _sparkle(ImageDraw.Draw(image), c, c, S * .29, (255, 214, 170, 255) if state != 'idle' else ACCENT + (255,))
    return image.resize((image.width // SCALE, image.height // SCALE), Image.LANCZOS)


def ring(progress, size=72):
    """One frame of the expanding ring where Starfall clicks (progress 0..1)."""
    S = size * SCALE
    image = Image.new('RGBA', (S, S), (0, 0, 0, 0))
    r = (8 + 26 * progress) * SCALE
    alpha = int(230 * (1 - progress) ** 1.3)
    width = max(SCALE, int((4 - 2.5 * progress) * SCALE))
    ImageDraw.Draw(image).ellipse((S / 2 - r, S / 2 - r, S / 2 + r, S / 2 + r), outline=DEEP + (alpha,), width=width)
    ImageDraw.Draw(image).ellipse((S / 2 - 3 * SCALE, S / 2 - 3 * SCALE, S / 2 + 3 * SCALE, S / 2 + 3 * SCALE),
                                  fill=DEEP + (int(255 * (1 - progress)),))
    return image.resize((size, size), Image.LANCZOS)


def companion(state='listening', phase=0, frames=8, size=30):
    """The floating star that is Starfall during a session. listening: a soft pulse; thinking: it turns;
    acting: warmer and brighter; idle: dim. One frame of `frames` per state, drawn once and reused."""
    S = size * SCALE
    pad = 14 * SCALE  # room for the glow
    W = S + 2 * pad
    image = Image.new('RGBA', (W, W), (0, 0, 0, 0))
    c = W / 2
    wave = (1 + math.sin(2 * math.pi * phase / frames)) / 2
    colour = {'listening': ACCENT, 'thinking': ACCENT, 'acting': DEEP, 'idle': (170, 150, 130)}[state]
    glow_alpha = {'listening': 90 + int(110 * wave), 'thinking': 150, 'acting': 170 + int(60 * wave), 'idle': 40}[state]
    glow_size = {'listening': .50 + .10 * wave, 'thinking': .48, 'acting': .55 + .06 * wave, 'idle': .40}[state]
    angle = (math.pi / 2) * phase / frames if state == 'thinking' else 0.0
    shadow = Image.new('RGBA', (W, W), (0, 0, 0, 0))
    ImageDraw.Draw(shadow).ellipse((c - S * .42, c - S * .38, c + S * .42, c + S * .46), fill=(0, 0, 0, 90))
    image = Image.alpha_composite(image, shadow.filter(ImageFilter.GaussianBlur(5 * SCALE)))
    glow = Image.new('RGBA', (W, W), (0, 0, 0, 0))
    _sparkle(ImageDraw.Draw(glow), c, c, S * glow_size, colour + (glow_alpha,), 2.4, angle)
    image = Image.alpha_composite(image, glow.filter(ImageFilter.GaussianBlur(6 * SCALE)))
    core = (255, 226, 190) if state != 'idle' else (205, 190, 175)
    _sparkle(ImageDraw.Draw(image), c, c, S * .46, colour + (255,), 3.0, angle)
    _sparkle(ImageDraw.Draw(image), c, c, S * .22, core + (255,), 3.0, angle)
    return image.resize((W // SCALE, W // SCALE), Image.LANCZOS)


# ---- presence: the floating star, in four clearly different states, with its state written under it -------
STATES = {  # state: (colour, label)
    'ready': ((244, 180, 126), 'Getting ready'),
    'listening': ((244, 180, 126), 'Listening'),
    'hearing': ((255, 214, 160), 'Hearing you'),
    'thinking': ((150, 172, 255), 'Thinking'),
    'working': ((240, 132, 72), 'Working'),
    'idle': ((170, 150, 130), 'Paused'),
}
PRESENCE = (150, 96)    # the window: the star on top, its label below
STAR_BOX = 58           # the star's square inside it (hud.Hud.size)
STAR_X = (PRESENCE[0] - STAR_BOX) // 2
LABEL_FONT = 'C:/Windows/Fonts/seguisb.ttf'


def presence(state, phase, frames=12, level=0, label=None):
    """One frame of the floating star. listening: a slow warm breath; hearing: rings that grow with your voice
    (level 0..100); thinking: cool blue, turning, three dots circling; working: deep orange with a spinning arc.
    The label (default: the state's name) sits in a pill under the star."""
    colour, default = STATES.get(state, STATES['idle'])
    image = Image.new('RGBA', PRESENCE, (0, 0, 0, 0))
    image.alpha_composite(_presence_star(state, phase, frames, level, colour), (STAR_X, 0))
    pill = _label(label or default, colour)
    image.alpha_composite(pill, ((PRESENCE[0] - pill.width) // 2, STAR_BOX + 4))
    return image


def _presence_star(state, phase, frames, level, colour):
    S, pad = 30 * SCALE, 14 * SCALE
    W = S + 2 * pad
    c = W / 2
    t = (phase % frames) / frames
    wave = (1 + math.sin(2 * math.pi * t)) / 2
    voice = max(0.0, min(1.0, level / 100))
    image = Image.new('RGBA', (W, W), (0, 0, 0, 0))
    shadow = Image.new('RGBA', (W, W), (0, 0, 0, 0))
    ImageDraw.Draw(shadow).ellipse((c - S * .42, c - S * .38, c + S * .42, c + S * .46), fill=(0, 0, 0, 90))
    image = Image.alpha_composite(image, shadow.filter(ImageFilter.GaussianBlur(5 * SCALE)))
    effects = Image.new('RGBA', (W, W), (0, 0, 0, 0))
    draw = ImageDraw.Draw(effects)
    if state == 'hearing':      # sound rings, louder voice = brighter rings
        for k in (0, 1):
            f = (t + k / 2) % 1
            r = S * (.40 + .50 * f)
            draw.ellipse((c - r, c - r, c + r, c + r), outline=colour + (int((1 - f) ** 1.5 * (130 + 125 * voice)),),
                         width=int(1.6 * SCALE))
    elif state == 'thinking':   # three dots circling, a fading trail
        for k, alpha in enumerate((255, 160, 80)):
            a = 2 * math.pi * t - k * .45
            r, d = S * .64, 2.4 * SCALE * (1 - k * .18)
            x, y = c + r * math.cos(a), c + r * math.sin(a)
            draw.ellipse((x - d, y - d, x + d, y + d), fill=colour + (alpha,))
    elif state == 'working':    # a spinning arc on a faint ring
        r = S * .64
        draw.ellipse((c - r, c - r, c + r, c + r), outline=colour + (45,), width=int(1.5 * SCALE))
        start = 360 * t
        draw.arc((c - r, c - r, c + r, c + r), start, start + 110, fill=(255, 176, 120, 255), width=3 * SCALE)
    image = Image.alpha_composite(image, effects)
    glow_alpha, glow_size = {'ready': (90 + 120 * wave, .48 + .10 * wave), 'listening': (80 + 100 * wave, .46 + .08 * wave),
                             'hearing': (150 + 90 * voice, .50 + .16 * voice), 'thinking': (150, .48),
                             'working': (170 + 60 * wave, .54 + .05 * wave)}.get(state, (40, .40))
    angle = (math.pi / 2) * t if state == 'thinking' else 0.0
    glow = Image.new('RGBA', (W, W), (0, 0, 0, 0))
    _sparkle(ImageDraw.Draw(glow), c, c, S * glow_size, colour + (int(glow_alpha),), 2.4, angle)
    image = Image.alpha_composite(image, glow.filter(ImageFilter.GaussianBlur(6 * SCALE)))
    core = {'thinking': (226, 232, 255), 'idle': (205, 190, 175)}.get(state, (255, 230, 200))
    _sparkle(ImageDraw.Draw(image), c, c, S * .46, colour + (255,), 3.0, angle)
    _sparkle(ImageDraw.Draw(image), c, c, S * .22, core + (255,), 3.0, angle)
    return image.resize((W // SCALE, W // SCALE), Image.LANCZOS)


def _label(text, colour):
    from PIL import ImageFont
    font = ImageFont.truetype(LABEL_FONT, 14 * SCALE)
    h, dot, padx = 24 * SCALE, 7 * SCALE, 10 * SCALE
    w = min(int(font.getlength(text) + 2 * padx + dot + 7 * SCALE), (PRESENCE[0] - 2) * SCALE)
    image = Image.new('RGBA', (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((0, 0, w - 1, h - 1), h // 2, fill=(23, 23, 27, 235), outline=colour + (150,), width=SCALE)
    draw.ellipse((padx, (h - dot) / 2, padx + dot, (h + dot) / 2), fill=colour + (255,))
    draw.text((padx + dot + 6 * SCALE, h / 2), text, font=font, fill=(238, 236, 232, 255), anchor='lm')
    return image.resize((w // SCALE, h // SCALE), Image.LANCZOS)


def edge_strip(length, thickness, side):
    """One side of the glow round the screen: warm light fading inward from the edge, with a thin bright line at
    the edge itself (Starfall has the mouse and keyboard). side: top, bottom, left or right."""
    column = Image.new('RGBA', (1, thickness))
    pixels = []
    for d in range(thickness):
        k = d / thickness
        mix = tuple(int(a + (b - a) * k) for a, b in zip(DEEP, ACCENT))
        pixels.append((233, 141, 84, 235) if d < 2 else mix + (int(150 * (1 - k) ** 2.4),))
    column.putdata(pixels)
    strip = column.resize((length, thickness), Image.NEAREST)   # top: brightest along the top edge
    if side == 'bottom':return strip.transpose(Image.FLIP_TOP_BOTTOM)
    if side == 'left':return strip.rotate(90, expand=True)
    if side == 'right':return strip.rotate(90, expand=True).transpose(Image.FLIP_LEFT_RIGHT)
    return strip
