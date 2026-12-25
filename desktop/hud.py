"""Starfall's presence on screen during a session: one small floating star and, beside it, a short note.

The star shows its state, and says it in a label under it: Listening (a slow warm breath), Hearing you (rings
that grow with your voice), Thinking (cool blue, turning, dots circling) and Working (deep orange, a spinning arc;
a checklist during a step plan). The note shows what was heard, the current step and short answers, then
fades. Both are click-through (every click reaches what is behind them), never take focus, and never appear in
the screenshots Starfall sends. The star flies in from the button, rests near the top right and moves near where
Starfall is working without covering it; it does not react to your pointer. Only an approval (Allow / Cancel) is
clickable, and only while it asks.
"""
import ctypes
from ctypes import wintypes
import re
import time
import tkinter as tk

from PIL import Image, ImageDraw, ImageFont, ImageTk

import layered
from progress import plain_checklist

BG = '#17171b'; PANEL = '#26262c'; BORDER = '#34343c'; TEXT = '#eeece8'; MUTED = '#a6a29b'; DIM = '#77746e'
ACCENT = '#f4b47e'; BAD = '#ff7b7b'
GWL_EXSTYLE = -20; NOACTIVATE = 0x08000000; TOOLWINDOW = 0x80; TRANSPARENT = 0x20; LAYERED = 0x80000
EXCLUDE_FROM_CAPTURE = 0x11
FONT_FILE = 'C:/Windows/Fonts/seguisb.ttf'
QUIET_CAPTIONS = {'', '…', 'Listening… just talk'}  # the star already says these

_u = ctypes.windll.user32
_u.GetWindowLongPtrW.restype = ctypes.c_ssize_t
_u.SetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t]
_u.GetParent.restype = wintypes.HWND


def hwnd_of(window):
    window.update_idletasks()
    return _u.GetParent(window.winfo_id()) or window.winfo_id()


def style(window, click_through=False, activate=False, capture=False):
    """Starfall overlay styles for a Tk toplevel: no taskbar button, no focus, not in screenshots."""
    hwnd = hwnd_of(window)
    flags = _u.GetWindowLongPtrW(hwnd, GWL_EXSTYLE) | TOOLWINDOW
    flags = flags | NOACTIVATE if not activate else flags & ~NOACTIVATE
    if click_through:flags |= TRANSPARENT | LAYERED
    _u.SetWindowLongPtrW(hwnd, GWL_EXSTYLE, flags)
    if not capture:exclude_from_capture(window)
    return hwnd


def exclude_from_capture(window):
    import os
    if os.environ.get('STARFALL_CAPTURE_OVERLAY') == '1':return False  # design review screenshots only
    try:return bool(_u.SetWindowDisplayAffinity(hwnd_of(window), EXCLUDE_FROM_CAPTURE))
    except (OSError, AttributeError):return False


def rounded_corners(window, border=None):
    """Windows 11 rounds the panel's corners itself (smooth), and can colour its 1 px border."""
    hwnd = hwnd_of(window)
    dwm = ctypes.windll.dwmapi
    dwm.DwmSetWindowAttribute(hwnd, 33, ctypes.byref(ctypes.c_int(2)), 4)  # DWMWA_WINDOW_CORNER_PREFERENCE: round
    if border:
        r, g, b = (int(border[i:i + 2], 16) for i in (1, 3, 5))
        dwm.DwmSetWindowAttribute(hwnd, 34, ctypes.byref(ctypes.c_uint(r | g << 8 | b << 16)), 4)  # DWMWA_BORDER_COLOR


def panel(root):
    window = tk.Toplevel(root, bg=BG)
    window.withdraw(); window.overrideredirect(True); window.attributes('-topmost', True)
    return window


def _rgb(hex_colour):return tuple(int(hex_colour[i:i + 2], 16) for i in (1, 3, 5))


def chip_image(label, accent=False, height=28):
    """A pill-shaped button (Allow / Cancel), drawn smooth on the card's background."""
    font = ImageFont.truetype(FONT_FILE, 13 * 4)
    width = int(font.getlength(label) / 4) + 28
    W, H = width * 4, height * 4
    image = Image.new('RGBA', (W, H), _rgb(BG) + (255,))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((0, 0, W - 1, H - 1), radius=H // 2, fill=_rgb(ACCENT) if accent else _rgb(PANEL))
    draw.text((W / 2, H / 2), label, font=font, fill=_rgb(BG) if accent else _rgb(TEXT), anchor='mm')
    return image.resize((width, height), Image.LANCZOS)


def plain(text):
    """Markdown answer → short plain text for the note."""
    text = re.sub(r'```.*?```', ' (code) ', text, flags=re.S)
    text = re.sub(r'^#{1,6}\s*', '', text, flags=re.M)
    text = re.sub(r'^\s*[-*+]\s+', '• ', text, flags=re.M)
    return re.sub(r'\*\*|`', '', text).strip()


class Hud:
    NOTE_W = 340   # the note's width
    CARD_W = 400   # the approval card's width
    FRAMES = 12
    FRAME_CACHE = 240   # drawn star frames kept (each a small GDI bitmap); the oldest go first

    def __init__(self, root, callbacks=None):
        self.root = root; self.is_open = False
        self.state = 'idle'; self.level = 0; self.busy = False; self.muted = False; self.see_screen = True
        self.controlling = False; self.caption_text = ''
        self.card_text = ''; self.card_kind = 'answer'; self.card_done_at = None; self.card_ttl = 0
        self.approval = None; self.card_rendered = None
        self.screen_w, self.screen_h = root.winfo_screenwidth(), root.winfo_screenheight()
        self.timer = None; self.phase = 0
        # the star
        self.star = layered.LayeredWindow(root, click_through=True)
        self.frames = {}
        self.step = None
        size = layered.STAR_BOX  # the star's square; its label hangs below it
        self.size = size
        self.home = (self.screen_w - size - 70, int(self.screen_h * .16))
        self.pos = list(self.home); self.goal = list(self.home); self.move_from = None; self.move_s = .35
        self.work_until = 0
        # the note beside it (click-through)
        self.note = panel(root)
        self.note_label = tk.Label(self.note, bg=BG, fg=TEXT, font=('Segoe UI', 10), justify='left', anchor='w',
                                   wraplength=self.NOTE_W - 28, padx=14, pady=9)
        self.note_label.pack(fill='both')
        self.note_text = ''; self.note_until = 0
        # the approval card (clickable, only while it asks)
        self.card = panel(root)
        self.cc = tk.Canvas(self.card, width=self.CARD_W, height=120, bg=BG, highlightthickness=0, bd=0); self.cc.pack()
        self.chips = {}
        self.styled = False
        self.renderer = None  # the drawing overlay, made on the first drawing (the native face draws its own)

    # ---- lifecycle ------------------------------------------------------------------------------
    def open(self, start=None):
        """Show the star. start: where it flies in from (the button you clicked), else it appears at home."""
        if self.is_open:return
        self.is_open = True
        if not self.styled:
            for window, through in ((self.note, True), (self.card, False)):
                window.geometry('+-4000+-4000'); window.deiconify()
                style(window, click_through=through); rounded_corners(window, BORDER)
                window.withdraw()
            self.set_note_alpha(.96)  # a layered window needs its opacity set to show
            self.styled = True
        self.goal = list(self.home)
        self.pos = [int(v) for v in start] if start else list(self.home)
        self.move_from = (tuple(self.pos), time.monotonic()) if start else None
        self.move_s = .6
        self.show_star()
        if self.timer is None:self.tick()

    def close(self):
        self.is_open = False
        self.star.hide(); self.note.withdraw(); self.card.withdraw()
        if self.renderer:self.renderer.clear()
        if self.timer:self.root.after_cancel(self.timer); self.timer = None
        self.approval = None; self.note_text = ''; self.caption_text = ''

    # ---- state ---------------------------------------------------------------------------------
    def set_state(self, state):self.state = 'working' if state == 'acting' else state

    def set_step(self, step):self.step = step

    def set_level(self, level):self.level = max(0, min(100, level))

    def set_busy(self, busy):
        self.busy = busy
        if not busy:
            self.work_until = time.monotonic() + 2.5  # stay near the work a moment, then go home
            if not self.card_done_at:self.note_until = min(self.note_until, time.monotonic() + 4)

    def set_control(self, enabled):self.controlling = enabled

    def caption(self, text):
        """What was heard, the current step, a short status: shown in the note beside the star."""
        text = ' '.join(str(text).split())
        self.caption_text = text
        if text in QUIET_CAPTIONS:
            if not self.card_done_at:self.hide_note()
            return
        if self.card_done_at and time.monotonic() < self.note_until:return  # an answer is being read
        self.say(text, 6 if not self.busy else 30)

    # ---- the note ------------------------------------------------------------------------------
    def progress(self, rows):
        self.card_done_at = None
        self.caption_text = plain_checklist(rows)
        self.note_label.configure(fg=TEXT)
        self.say(self.caption_text, 30)

    def say(self, text, seconds):
        lines = text.splitlines()
        if len(lines) > 9:text = '\n'.join(lines[:9]) + '\n…'
        if len(text) > 520:text = text[:517].rstrip() + '…'
        self.note_text = text
        self.note_until = time.monotonic() + seconds
        if self.is_open:
            self.set_note_alpha(.96)
            self.note_label.configure(text=text)
            self.place()

    def set_note_alpha(self, value):
        """Tk rewrites the window style when it sets opacity, dropping click-through: set it again every time."""
        self.note.attributes('-alpha', value)
        hwnd = hwnd_of(self.note)
        _u.SetWindowLongPtrW(hwnd, GWL_EXSTYLE, _u.GetWindowLongPtrW(hwnd, GWL_EXSTYLE) | TRANSPARENT | LAYERED | NOACTIVATE)

    def hide_note(self):
        self.note_text = ''; self.note_until = 0; self.note.withdraw()

    # ---- answers -------------------------------------------------------------------------------
    def card_begin(self, kind='answer'):
        self.card_kind = kind; self.card_text = ''; self.card_done_at = None; self.approval = None
        self.card_rendered = None

    def card_stream(self, text, at=None):
        self.card_text = text
        self.say(plain(text), 60)

    def card_done(self, text, kind='answer', at=None):
        """at: where the answer is about (screen pixels); this fallback always answers in the note."""
        self.card_kind = kind; self.card_text = text; self.card_done_at = time.monotonic()
        self.note_label.configure(fg=BAD if kind == 'error' else TEXT)
        self.say(plain(text), min(40, max(6, 3 + len(text.split()) * .3)))  # time to read, then fade

    def dismiss_card(self):
        self.card_done_at = None; self.card_text = ''; self.approval = None
        self.card.withdraw(); self.hide_note(); self.note_label.configure(fg=TEXT)

    def answer(self, text, at=None, kind='answer', keep=False, seconds=None):
        self.note_label.configure(fg=BAD if kind == 'error' else TEXT)
        self.say(plain(text), seconds or 30)

    def answer_hide(self):pass

    # ---- the motion layer and drawings (the native face draws these; this fallback keeps it light) ------------
    def motion(self, kind, **data):
        """glide / aim / act / typing / pilot_end: the real pointer already shows where Starfall works. Called
        from the worker's reader thread, so it must not touch Tk."""

    def draw(self, event):
        if self.renderer is None:
            from overlay import Renderer
            window = tk.Toplevel(self.root)
            window.overrideredirect(True)
            window.configure(bg='#010101')
            window.attributes('-transparentcolor', '#010101')
            window.attributes('-topmost', True)
            canvas = tk.Canvas(window, bg='#010101', highlightthickness=0)
            canvas.pack(fill='both', expand=True)
            window.withdraw()
            self.renderer = Renderer(canvas, window)
        self.renderer.draw(event, self.screen_w, self.screen_h)
        style(self.renderer.window, click_through=True)

    def ask(self, summary, reason, answer, timeout_s=55, title='Allow this action?', voice=True):
        """The one clickable thing: Allow / Cancel, beside the star. answer(bool) is called once."""
        self.card_begin('approval')
        self.approval = {'answer': answer, 'deadline': time.monotonic() + timeout_s, 'voice': voice}
        self.card_text = f'**{title}**\n{summary}\n{reason}'.strip()
        self.hide_note()
        self.render_card()
        self.root.after(30, lambda: self.approval and self.render_card())  # height is right once it is on screen

    def answer_approval(self, value):
        approval, self.approval = self.approval, None
        if approval:
            self.card.withdraw(); self.card_text = ''; approval['answer'](value)

    def render_card(self):
        if not self.is_open or not self.approval:return
        self.cc.delete('all')
        title, _, rest = plain(self.card_text).partition('\n')
        self.cc.create_text(20, 16, text=title, anchor='nw', fill=TEXT, font=('Segoe UI Semibold', 11), width=self.CARD_W - 40)
        body = self.cc.create_text(20, 42, text=rest, anchor='nw', fill=MUTED, font=('Segoe UI', 10), width=self.CARD_W - 40)
        bottom = self.cc.bbox(body)[3] if rest else 40
        y = bottom + 26
        left = self.chip('Allow', self.CARD_W - 20, y, lambda: self.answer_approval(True), accent=True)
        self.chip('Cancel', left - 8, y, lambda: self.answer_approval(False))
        if self.approval.get('voice', True):
            self.cc.create_text(20, y, text='or say “yes” or “no”', anchor='w', fill=DIM, font=('Segoe UI', 9))
        height = y + 26
        self.cc.configure(height=height)
        rounded_corners(self.card, ACCENT)
        x, top = self.beside(self.CARD_W, height)
        self.card.geometry(f'{self.CARD_W}x{height}+{x}+{top}')
        if self.card.state() == 'withdrawn':self.card.deiconify()

    def chip(self, label, right, y, action, accent=False):
        key = (label, accent)
        if key not in self.chips:self.chips[key] = ImageTk.PhotoImage(chip_image(label, accent))
        image = self.chips[key]
        tag = 'chip_' + label
        self.cc.create_image(right, y, image=image, anchor='e', tags=tag)
        self.cc.tag_bind(tag, '<ButtonRelease-1>', lambda e: action())
        self.cc.tag_bind(tag, '<Enter>', lambda e: self.cc.configure(cursor='hand2'))
        self.cc.tag_bind(tag, '<Leave>', lambda e: self.cc.configure(cursor=''))
        return right - image.width()

    # ---- where the star goes -------------------------------------------------------------------
    def fly_to(self, x, y, duration=.25):
        """Starfall is about to act at (x, y) (screen pixels): rest near it, never on it."""
        self.set_state('acting')
        self.busy_spot = (x, y)
        self.move_near(x, y)

    def move_near(self, x, y):
        s, margin = self.size, 70
        for dx, dy in ((margin, -margin - s), (-margin - s, -margin - s), (margin, margin), (-margin - s, margin)):
            gx, gy = x + dx, y + dy
            if 8 <= gx <= self.screen_w - s - 8 and 8 <= gy <= self.screen_h - s - 60:
                self.glide(gx, gy); return
        self.glide(*self.home)

    def glide(self, x, y):
        if [int(x), int(y)] == [int(v) for v in self.goal]:return
        self.move_from = (tuple(self.pos), time.monotonic()); self.move_s = .35
        self.goal = [int(x), int(y)]

    def beside(self, width, height):
        """Where a panel goes next to the star: to its left if there is room, else to its right; kept on screen."""
        x, y = self.pos
        clear = 34  # the state label under the star is wider than the star
        left = x - width - 6 - clear
        px = left if left >= 8 else x + self.size + 6 + clear
        py = min(max(8, y + 4), self.screen_h - height - 56)
        return int(px), int(py)

    def place(self):
        if not self.note_text:return
        self.note.update_idletasks()
        w = max(120, min(self.NOTE_W, self.note_label.winfo_reqwidth()))
        h = self.note_label.winfo_reqheight()
        x, y = self.beside(w, h)
        self.note.geometry(f'{w}x{h}+{x}+{y}')
        if self.note.state() == 'withdrawn':self.note.deiconify()

    def show_star(self):
        state = self.state if self.state in layered.STATES else 'idle'
        if self.muted:state = 'idle'
        level = min(3, self.level * 4 // 100) * 33 if state == 'hearing' else 0   # 4 loudness steps
        key = (state, self.phase % self.FRAMES, level)
        frame = self.frames.get(key)
        if frame is None:
            frame = self.frames[key] = layered.Frame(layered.presence(state, key[1], self.FRAMES, level))
            while len(self.frames) > self.FRAME_CACHE:self.frames.pop(next(iter(self.frames))).close()
        self.star.show(frame, self.pos[0] - layered.STAR_X, self.pos[1])

    # ---- one loop for movement, animation and fading -------------------------------------------
    def tick(self):
        if not self.is_open:self.timer = None; return
        now = time.monotonic()
        self.phase += 1
        # back home after the work is done
        if not self.busy and self.work_until and now > self.work_until:
            self.work_until = 0; self.glide(*self.home)
        # movement: a quick eased glide
        if self.move_from:
            (sx, sy), started = self.move_from
            k = min(1.0, (now - started) / self.move_s); e = k * k * (3 - 2 * k)
            self.pos = [round(sx + (self.goal[0] - sx) * e), round(sy + (self.goal[1] - sy) * e)]
            if k >= 1:self.move_from = None
            if self.note_text:self.place()
            if self.approval:self.render_card()
        self.show_star()
        # the note fades when it has been up long enough to read
        if self.note_text and now > self.note_until and not self.busy:
            left = .6 - (now - self.note_until)
            if left <= 0:
                self.hide_note(); self.set_note_alpha(.96)
                if self.card_done_at:self.card_done_at = None; self.card_text = ''; self.note_label.configure(fg=TEXT)
            else:self.set_note_alpha(max(.05, .96 * left / .6))
        if self.approval and now > self.approval['deadline']:self.answer_approval(False)
        moving = self.move_from is not None
        self.timer = self.root.after(16 if moving else 50, self.tick)
