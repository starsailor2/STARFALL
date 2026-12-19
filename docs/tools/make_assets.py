"""Make the README's pictures and demo video from Starfall's own artwork code and a real run.

    .venv\\Scripts\\python.exe docs\\tools\\make_assets.py [--no-video]

Inputs: docs/assets/screens/base/*.png (real final screens of tests/live_task.py runs, private parts blurred by
redact_screens.py) and the timings, steps and click points of the 5-step run in its session log (copied below).
Starfall's star, note, cards and "in control" border are excluded from screen capture on purpose
(hud.exclude_from_capture), so a screenshot never shows them; here they are drawn back with the same code
(layered.presence, hud.chip_image, hud's colours and sizes) where hud.py would place them. The mouse pointer
(the real one, which Starfall moves) is not in screenshots either and is drawn at the click points from the log.
Needs ffmpeg on PATH for the narrated replay video (demo.mp4).
"""
import math
from pathlib import Path
import random
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'desktop'))
from PIL import Image, ImageDraw, ImageFilter, ImageFont  # noqa: E402

import layered  # noqa: E402
from hud import ACCENT, BG, BORDER, DIM, MUTED, PANEL, TEXT, chip_image  # noqa: E402

ASSETS = ROOT / 'docs/assets'
BASE = ASSETS / 'screens/base'
SW, SH = 1920, 1080          # the screen the run used (125 % scaling: 10 pt = 17 px)
STAR = 58                    # the floating star's window size (hud.Hud.size)
HOME = (SW - STAR - 40, int(SH * .16))
FONTS = 'C:/Windows/Fonts/'
DEEP_RGB = layered.DEEP
GOAL = "open MrBeast's channel on YouTube, go to his latest video and like it"
PLAN = ['Open YouTube', "Click YouTube's search box, type MrBeast, and press Enter",
        "Click MrBeast's channel in the YouTube search results", "Open the Videos tab and select MrBeast's latest video",
        'Click Like on the video']           # state/live-task-pgsnee3b/session-log.jsonl
SEARCH_BOX, CHANNEL, LIKE = (760, 136), (1282, 274), (1057, 1018)   # click points from that log (screen pixels)


def font(name, size):return ImageFont.truetype(FONTS + name, size)
def rgb(hex_colour):return tuple(int(hex_colour[i:i + 2], 16) for i in (1, 3, 5))
def ease(k):k = max(0.0, min(1.0, k)); return k * k * (3 - 2 * k)


UI, SEMI, BOLD, MONO = (lambda s: font('segoeui.ttf', s)), (lambda s: font('seguisb.ttf', s)), \
    (lambda s: font('segoeuib.ttf', s)), (lambda s: font('consola.ttf', s))


def wrap(text, f, width):
    lines = []
    for para in text.split('\n'):
        line = ''
        for word in para.split(' '):
            trial = (line + ' ' + word).strip()
            if f.getlength(trial) <= width or not line:line = trial
            else:lines.append(line); line = word
        lines.append(line)
    return lines


def rounded_panel(size, fill, border, radius=8, alpha=255):
    w, h = size
    big = Image.new('RGBA', (w * 4, h * 4), (0, 0, 0, 0))
    ImageDraw.Draw(big).rounded_rectangle((0, 0, w * 4 - 1, h * 4 - 1), radius * 4, fill=rgb(fill) + (alpha,),
                                          outline=rgb(border) + (255,), width=4)
    return big.resize((w, h), Image.LANCZOS)


# ---- Starfall's overlay, drawn the way hud.py draws it -------------------------------------------------
def note_image(text, fg=TEXT):
    """hud.Hud.note: Segoe UI 10 pt, wrap 312 px, padding 14 x 9, width 120..340, 96 % opaque, rounded."""
    f = UI(17)
    lines = wrap(text, f, 312)
    lh = 23
    w = max(120, min(340, int(max(f.getlength(l) for l in lines)) + 30))
    h = len(lines) * lh + 18
    image = rounded_panel((w, h), BG, BORDER, alpha=245)
    draw = ImageDraw.Draw(image)
    for i, line in enumerate(lines):draw.text((15, 9 + i * lh), line, font=f, fill=rgb(fg))
    return image


def card_image(title, summary, reason, voice=True):
    """hud.Hud.render_card: the one clickable thing (Allow / Cancel), accent border."""
    W = 400
    tf, bf, hf = SEMI(18), UI(17), UI(15)
    title_lines = wrap(title, tf, W - 40)
    body = '\n'.join(x for x in (summary, reason) if x)
    body_lines = wrap(body, bf, W - 40) if body else []
    top = 16 + 26 * len(title_lines)
    bottom = top + 23 * len(body_lines) if body_lines else 40
    y = bottom + 26
    H = y + 26
    image = rounded_panel((W, H), BG, ACCENT)
    draw = ImageDraw.Draw(image)
    for i, line in enumerate(title_lines):draw.text((20, 14 + i * 26), line, font=tf, fill=rgb(TEXT))
    for i, line in enumerate(body_lines):draw.text((20, top + i * 23), line, font=bf, fill=rgb(MUTED))
    allow, cancel = chip_image('Allow', accent=True), chip_image('Cancel')
    image.alpha_composite(allow.convert('RGBA'), (W - 20 - allow.width, y - allow.height // 2))
    image.alpha_composite(cancel.convert('RGBA'), (W - 20 - allow.width - 8 - cancel.width, y - cancel.height // 2))
    if voice:draw.text((20, y), 'or say “yes” or “no”', font=hf, fill=rgb(DIM), anchor='lm')
    return image


def near(x, y):
    """hud.Hud.move_near: rest beside the work, never on it."""
    for dx, dy in ((70, -70 - STAR), (-70 - STAR, -70 - STAR), (70, 70), (-70 - STAR, 70)):
        gx, gy = x + dx, y + dy
        if 8 <= gx <= SW - STAR - 8 and 8 <= gy <= SH - STAR - 60:return gx, gy
    return HOME


def beside(star_at, w, h):
    """hud.Hud.beside: a panel goes left of the star if there is room, else right; kept on screen."""
    x, y = star_at
    left = x - w - 6
    return int(left if left >= 8 else x + STAR + 6), int(min(max(8, y + 4), SH - h - 56))


_cursor = None
def cursor_image():
    global _cursor
    if _cursor is None:
        k = 4 * 1.3
        pts = [(0, 0), (0, 20), (5, 15.5), (8.5, 23), (11.5, 21.8), (8, 14.5), (14.5, 14.5)]
        big = Image.new('RGBA', (int(20 * k) + 16, int(26 * k) + 16), (0, 0, 0, 0))
        shadow = Image.new('RGBA', big.size, (0, 0, 0, 0))
        ImageDraw.Draw(shadow).polygon([(8 + x * k + 6, 8 + y * k + 8) for x, y in pts], fill=(0, 0, 0, 110))
        big = Image.alpha_composite(big, shadow.filter(ImageFilter.GaussianBlur(8)))
        ImageDraw.Draw(big).polygon([(8 + x * k, 8 + y * k) for x, y in pts], fill=(255, 255, 255, 255),
                                    outline=(0, 0, 0, 255), width=6)
        _cursor = big.resize((big.width // 4, big.height // 4), Image.LANCZOS)
    return _cursor


_companions = {}
def companion(state, phase):
    """The floating star with its state label (layered.presence), as hud.Hud.show_star draws it."""
    state = {'acting': 'working', 'idle': 'ready'}.get(state, state)
    key = (state, phase % 12)
    if key not in _companions:_companions[key] = layered.presence(state, phase % 12, 12, 66 if state == 'hearing' else 0)
    return _companions[key]


def control_glow(image):
    """glow.ControlGlow: the thin warm border that says Starfall has the mouse and keyboard."""
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 0, SW - 1, SH - 1), outline=rgb('#3a2a20'), width=4)
    draw.rectangle((2, 2, SW - 3, SH - 3), outline=rgb('#a9764f'), width=2)


def compose(screen, *, star=None, state='acting', phase=0, note=None, note_fg=TEXT, card=None, pointer=None,
            glow=True):
    """One screen with Starfall's overlay on it. star: position, or None for its home spot."""
    image = screen.convert('RGBA').copy()
    if glow:control_glow(image)
    at = star or HOME
    if pointer:
        image.alpha_composite(cursor_image(), (int(pointer[0]) - 2, int(pointer[1]) - 2))
    image.alpha_composite(companion(state, phase), (int(at[0]) - layered.STAR_X, int(at[1])))
    for panel in ((card_image(*card) if card else None), (note_image(note, note_fg) if note else None)):
        if panel:image.alpha_composite(panel, beside(at, panel.width, panel.height))
    return image


def screens():
    return {name: Image.open(BASE / f'{name}.png').convert('RGB') for name in ('search', 'results', 'video')}


# ---- still pictures ----------------------------------------------------------------------------------
def starfield(w, h, seed=7, top=(14, 13, 20), bottom=(27, 21, 30), clear=None):
    image = Image.new('RGB', (w, h))
    draw = ImageDraw.Draw(image)
    for y in range(h):
        k = y / max(1, h - 1)
        draw.line((0, y, w, y), fill=tuple(int(a + (b - a) * k) for a, b in zip(top, bottom)))
    rnd = random.Random(seed)
    for _ in range(int(w * h / 2600)):
        x, y, r = rnd.uniform(0, w), rnd.uniform(0, h), rnd.choice((.6, .8, 1, 1.2, 1.6))
        a = rnd.randint(60, 200)
        if clear and clear[0] <= x <= clear[2] and clear[1] <= y <= clear[3]:continue
        draw.ellipse((x - r, y - r, x + r, y + r), fill=(a, int(a * .93), int(a * .85)))
    return image.convert('RGBA')


def glow_spot(image, cx, cy, radius, colour, alpha):
    spot = Image.new('RGBA', image.size, (0, 0, 0, 0))
    ImageDraw.Draw(spot).ellipse((cx - radius, cy - radius, cx + radius, cy + radius), fill=colour + (alpha,))
    return Image.alpha_composite(image, spot.filter(ImageFilter.GaussianBlur(radius * .6)))


def pill(draw, x, y, label, f, outline=ACCENT, fill=None, fg=TEXT, pad=18, h=40):
    w = int(f.getlength(label)) + 2 * pad
    draw.rounded_rectangle((x, y, x + w, y + h), h // 2, outline=rgb(outline), width=2,
                           fill=rgb(fill) if fill else None)
    draw.text((x + w / 2, y + h / 2), label, font=f, fill=rgb(fg), anchor='mm')
    return x + w


def banner():
    W, H = 1600, 520
    image = starfield(W, H, clear=(540, 100, 1580, 430))
    image = glow_spot(image, 300, 260, 230, DEEP_RGB, 70)
    big = layered.companion('acting', 2, 8, size=210)
    image.alpha_composite(big, (300 - big.width // 2, 260 - big.height // 2))
    draw = ImageDraw.Draw(image)
    draw.text((560, 120), 'Starfall', font=SEMI(124), fill=rgb(TEXT))
    draw.text((566, 288), 'Talk to your Windows PC. Watch it do the work.', font=UI(38), fill=rgb(MUTED))
    x = 566
    for label in ('Speech stays on your PC', 'Plans in steps', 'Moves the real pointer', 'Asks before risky actions'):
        x = pill(draw, x, 370, label, UI(21)) + 12
    image.convert('RGB').save(ASSETS / 'banner.png', optimize=True)


def star_states():
    """The button (bottom right, always) and the floating star (during a session), animated."""
    W, H = 1200, 470
    frames = []
    labels_button = [('idle', 'Ready', 'click or Ctrl+Space'), ('listening', 'Session on', 'warm ring'),
                     ('working', 'Working', 'full ring')]
    labels_comp = [('listening', 'slow warm breath', 0, None), ('hearing', 'rings follow your voice', 70, None),
                   ('thinking', 'cool blue, dots circle', 0, None), ('working', 'spinning arc, the step', 0, 'Working · 2/4')]
    buttons = [layered.star(s, size=96) for s, _, _ in labels_button]
    for phase in range(12):
        image = Image.new('RGBA', (W, H), rgb(BG) + (255,))
        draw = ImageDraw.Draw(image)
        draw.text((40, 28), 'THE BUTTON', font=SEMI(17), fill=rgb(DIM))
        draw.text((40, 262), 'THE FLOATING STAR  ·  during a session', font=SEMI(17), fill=rgb(DIM))
        for i, ((_, name, hint), art) in enumerate(zip(labels_button, buttons)):
            cx = 140 + i * 230
            image.alpha_composite(art, (cx - art.width // 2, 64))
            draw.text((cx, 186), name, font=SEMI(19), fill=rgb(TEXT), anchor='mm')
            draw.text((cx, 208), hint, font=UI(15), fill=rgb(MUTED), anchor='mm')
        for i, (state, hint, level, label) in enumerate(labels_comp):
            cx = 140 + i * 230
            art = layered.presence(state, phase, 12, level, label)
            art = art.resize((art.width * 3 // 2, art.height * 3 // 2), Image.LANCZOS)
            image.alpha_composite(art, (cx - art.width // 2, 292))
            draw.text((cx, 448), hint, font=UI(15), fill=rgb(MUTED), anchor='mm')
        draw.line((900, 40, 900, H - 40), fill=rgb(BORDER), width=1)
        draw.text((940, 64), 'Click-through', font=SEMI(19), fill=rgb(TEXT))
        draw.text((940, 92), 'every click reaches the app\nbehind it', font=UI(16), fill=rgb(MUTED), spacing=4)
        draw.text((940, 160), 'Never focused', font=SEMI(19), fill=rgb(TEXT))
        draw.text((940, 188), 'your typing stays where it is', font=UI(16), fill=rgb(MUTED))
        draw.text((940, 236), 'Not in screenshots', font=SEMI(19), fill=rgb(TEXT))
        draw.text((940, 264), 'Windows leaves it out of every\ncapture, so the model never\nsees or clicks it',
                  font=UI(16), fill=rgb(MUTED), spacing=4)
        draw.text((940, 372), 'Says its state', font=SEMI(19), fill=rgb(TEXT))
        draw.text((940, 400), 'in words, under the star', font=UI(16), fill=rgb(MUTED))
        frames.append(image.convert('RGB'))
    frames[0].save(ASSETS / 'star-states.gif', save_all=True, append_images=frames[1:], duration=90, loop=0,
                   optimize=True)


def moments(base):
    """Four real moments of a session, with the overlay drawn back in (crops at 1:1)."""
    blurred = base['video'].filter(ImageFilter.GaussianBlur(3))
    shots = [
        ('First click: one permission, asked once',
         compose(blurred, state='idle', glow=False,
                 card=('Allow Starfall?', 'Starfall will listen, see your screen and use your mouse and keyboard.',
                       'Asked only once. It works only while the star is lit. Move your mouse to pause it; click the '
                       'star or press Esc twice to stop.', False)), (1290, 140, 1910, 500)),
        ('Listening: what it heard, word for word',
         compose(blurred, state='listening', phase=3, glow=False,
                 note='Search for MrBeast on Youtube and open his channel. …'), (1290, 120, 1910, 480)),
        ('Working: step 2 of 5, pointer on the search box',
         compose(base['search'], star=near(*SEARCH_BOX), note=f'Step 2/5 · {PLAN[1]}', pointer=SEARCH_BOX), (330, 0, 950, 360)),
        ('Not sure? It asks: say “yes” or click Allow',
         compose(base['search'], star=near(*SEARCH_BOX), phase=5,
                 card=('Allow this action?', 'press return', 'the focused element is unknown')), (330, 0, 950, 360)),
    ]
    cw, ch, gap, label_h = 620, 360, 18, 44
    W, H = 2 * cw + 3 * gap, 2 * (ch + label_h) + 3 * gap
    sheet = Image.new('RGB', (W, H), rgb(BG))
    draw = ImageDraw.Draw(sheet)
    for i, (label, image, box) in enumerate(shots):
        x, y = gap + (i % 2) * (cw + gap), gap + (i // 2) * (ch + label_h + gap)
        draw.text((x + 2, y + 10), f'{i + 1}  {label}', font=SEMI(19), fill=rgb(TEXT))
        sheet.paste(image.crop(box).convert('RGB'), (x, y + label_h))
        draw.rectangle((x, y + label_h, x + cw - 1, y + label_h + ch - 1), outline=rgb(BORDER))
    sheet.save(ASSETS / 'ui-moments.png', optimize=True)


def live_session():
    """The live session report (hearing/live_report.py) from a real session: an excerpt, as a terminal."""
    lines = (ASSETS / 'data/live-report-excerpt.txt').read_text(encoding='utf-8').splitlines()
    f, fb = MONO(19), font('consolab.ttf', 19)
    lh, W = 29, 1400
    H = 70 + lh * len(lines) + 28
    image = Image.new('RGB', (W, H), (16, 16, 20))
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 0, W, 44), fill=(30, 30, 36))
    for i, c in enumerate(((255, 95, 86), (255, 189, 46), (39, 201, 63))):
        draw.ellipse((18 + i * 24, 15, 32 + i * 24, 29), fill=c)
    draw.text((W / 2, 22), 'hearing\\live_report.py  ·  a real session, as Starfall logged it', font=UI(17),
              fill=rgb(MUTED), anchor='mm')
    for i, line in enumerate(lines):
        y = 62 + i * lh
        if line.startswith('==='):draw.text((24, y), line, font=fb, fill=rgb(ACCENT)); continue
        if line.startswith('---') or line.startswith('sentences') or line.startswith('words'):
            draw.text((24, y), line, font=fb if line.startswith('---') else f, fill=rgb(TEXT)); continue
        if 'not your voice' in line:draw.text((24, y), line, font=f, fill=(255, 133, 120)); continue
        if '→' in line:draw.text((24, y), line, font=f, fill=rgb(MUTED)); continue
        if 'you said' in line:
            head, quote, tail = line.partition('“')
            said, _, rest = tail.partition('”')
            x = 24
            for part, colour, face in ((head + '“', TEXT, f), (said, ACCENT, fb), ('”' + rest, MUTED, f)):
                draw.text((x, y), part, font=face, fill=rgb(colour)); x += face.getlength(part)
            continue
        draw.text((24, y), line, font=f, fill=rgb(TEXT))
    image.save(ASSETS / 'live-session.png', optimize=True)


def hearing_chart():
    """Words heard right on the author's 41 recorded lines, clean and with noise mixed in (noise_bench.py)."""
    rows = [('Clean', 97.9, '18/19'), ('Fan, 20 dB', 93.7, '16/19'), ('Hiss, 20 dB', 91.6, '13/19'),
            ('Fan, 10 dB', 84.7, '11/19'), ('Hiss, 10 dB', 59.5, '6/19'), ('Other voices, 20 dB', 46.8, '4/19'),
            ('Other voices, 10 dB', 0.5, '0/19')]
    W, H = 1400, 640
    image = Image.new('RGB', (W, H), rgb(BG))
    draw = ImageDraw.Draw(image)
    draw.text((40, 30), 'How well it hears: the live pipeline on 41 recorded lines', font=SEMI(28), fill=rgb(TEXT))
    draw.text((40, 72), 'Share of words heard right, clean and with noise mixed in. Parakeet on a 2-core laptop CPU, '
                        'hearing/noise_bench.py.', font=UI(18), fill=rgb(MUTED))
    tiles = [('19/19', 'short commands exact'), ('21/21', 'names (LinkedIn, MrBeast…)'), ('0.78 s', 'median, words ready'),
             ('0', 'phantom sentences from noise')]
    for i, (big, small) in enumerate(tiles):
        x = 40 + i * 335
        draw.rounded_rectangle((x, 116, x + 315, 206), 12, fill=rgb(PANEL))
        draw.text((x + 22, 126), big, font=SEMI(38), fill=rgb(TEXT))
        draw.text((x + 22, 176), small, font=UI(17), fill=rgb(MUTED))
    left, right, top, bar_h, step = 300, W - 290, 250, 22, 48
    for v in (0, 25, 50, 75, 100):
        x = left + (right - left) * v / 100
        draw.line((x, top - 10, x, top + step * len(rows) - 14), fill=rgb(BORDER), width=1)
        draw.text((x, top + step * len(rows) - 4), f'{v}%', font=UI(15), fill=rgb(DIM), anchor='mt')
    for i, (label, value, commands) in enumerate(rows):
        y = top + i * step
        draw.text((left - 18, y + bar_h / 2), label, font=UI(18), fill=rgb(TEXT), anchor='rm')
        end = left + (right - left) * value / 100
        if end - left >= 8:draw.rounded_rectangle((left, y, end, y + bar_h), 4, fill=rgb(ACCENT))
        else:draw.rectangle((left, y, left + 2, y + bar_h), fill=rgb(ACCENT))
        draw.text((end + 10, y + bar_h / 2), f'{value:.1f}%', font=SEMI(17), fill=rgb(TEXT), anchor='lm')
        draw.text((W - 40, y + bar_h / 2), f'{commands} commands', font=UI(15), fill=rgb(MUTED), anchor='rm')
    image.save(ASSETS / 'hearing-bench.png', optimize=True)


# ---- the demo video ------------------------------------------------------------------------------------
class Demo:
    """A real run (state/live-task-pgsnee3b), replayed from its final screens and step log at its own pace."""
    W, H, FPS = 1280, 720, 15

    def __init__(self, base):
        self.base = base
        self.blurred = base['search'].filter(ImageFilter.GaussianBlur(14))
        self.scenes = []  # (seconds, function(t) -> (full screen image, camera (cx, cy, width), caption))
        self.plan_step = None

    def cam(self, a, b, t, over=.9):
        k = ease(t / over)
        return tuple(x + (y - x) * k for x, y in zip(a, b))

    def frame(self, n):
        t = n / self.FPS
        for seconds, scene in self.scenes:
            if t < seconds:return scene(t)
            t -= seconds
        return self.scenes[-1][1](self.scenes[-1][0])

    def render(self, folder):
        total = sum(s for s, _ in self.scenes)
        for n in range(int(total * self.FPS)):
            image, camera, caption, plan_index, *top = self.frame(n)
            if camera:
                cx, cy, w = camera
                h = w * 9 / 16
                x0 = min(max(0, cx - w / 2), SW - w); y0 = min(max(0, cy - h / 2), SH - h)
                image = image.crop((int(x0), int(y0), int(x0 + w), int(y0 + h)))
            image = image.convert('RGB').resize((self.W, self.H), Image.LANCZOS).convert('RGBA')
            self.annotate(image, caption, plan_index, bool(top))
            image.convert('RGB').save(folder / f'{n:05d}.png')
        return total

    def annotate(self, image, caption, plan_index, top=False):
        """Narration and the plan, styled apart from Starfall's own overlay."""
        draw = ImageDraw.Draw(image)
        tag = 'Real run, replayed from its step log over real screens'
        f = UI(14)
        w = int(f.getlength(tag)) + 24
        draw.rounded_rectangle((self.W - 16 - w, 14, self.W - 16, 40), 13, fill=(0, 0, 0, 170))
        draw.text((self.W - 16 - w / 2, 27), tag, font=f, fill=(220, 214, 205), anchor='mm')
        if plan_index is not None:
            pf, x0, y0 = UI(15), 16, self.H - 76 - 30 * len(PLAN) - 34
            layer = Image.new('RGBA', image.size, (0, 0, 0, 0))
            d = ImageDraw.Draw(layer)
            d.rounded_rectangle((x0, y0, x0 + 500, y0 + 34 + 30 * len(PLAN) + 10), 12, fill=(12, 12, 16, 225))
            d.text((x0 + 16, y0 + 10), 'PLAN  ·  from the fast model in 1.7 s', font=SEMI(13), fill=rgb(DIM))
            for i, step in enumerate(PLAN):
                y = y0 + 36 + i * 30
                done, now = i < plan_index, i == plan_index
                colour = rgb(ACCENT) if now else rgb(TEXT) if not done else rgb(DIM)
                mark = '●' if now else '✓' if done else '○'
                d.text((x0 + 16, y), mark, font=font('seguisym.ttf', 15), fill=colour)
                d.text((x0 + 40, y), f'{i + 1}. {step}'[:62], font=pf, fill=colour)
            image.alpha_composite(layer)
        if caption:
            cf = SEMI(22)
            w = int(cf.getlength(caption)) + 44
            layer = Image.new('RGBA', image.size, (0, 0, 0, 0))
            y = 52 if top else self.H - 62
            ImageDraw.Draw(layer).rounded_rectangle(((self.W - w) / 2, y, (self.W + w) / 2, y + 44), 22,
                                                     fill=(0, 0, 0, 190))
            ImageDraw.Draw(layer).text((self.W / 2, y + 22), caption, font=cf, fill=(250, 246, 240), anchor='mm')
            image.alpha_composite(layer)

    def card(self, title, lines, t):
        image = starfield(SW, SH, seed=3)
        image = glow_spot(image, SW / 2, 400, 260, DEEP_RGB, int(60 + 20 * math.sin(t * 3)))
        art = layered.companion('listening', int(t * 12), 8, size=220)
        image.alpha_composite(art, (int(SW / 2 - art.width / 2), int(400 - art.height / 2)))
        draw = ImageDraw.Draw(image)
        draw.text((SW / 2, 640), title, font=SEMI(110), fill=rgb(TEXT), anchor='mm')
        for i, line in enumerate(lines):
            draw.text((SW / 2, 750 + i * 60), line, font=UI(44), fill=rgb(MUTED), anchor='mm')
        return image

    def build(self):
        b = self.base
        full = (SW / 2, SH / 2, SW)
        home_cam = (1500, 300, 1280)
        heard = GOAL + ' …'

        def title(t):return self.card('Starfall', ['Click the star. Say what you want. Watch it happen.'], t), None, '', None
        def listening(t):
            note = 'Listening on Microphone (GHW-123P)' if t < 1.6 else heard
            cap = 'You talk. Speech becomes words on your PC, in about a second.'
            return compose(self.blurred, state='listening', phase=int(t * 14), note=note, glow=False), home_cam, cap, None
        def thinking(t):
            note = heard if t < 1.7 else f'Step 1/5 · {PLAN[0]}'
            state = 'thinking' if t < 1.7 else 'acting'
            plan = None if t < 1.7 else 0
            return (compose(self.blurred, state=state, phase=int(t * 14), note=note, glow=t >= 1.7), home_cam,
                    'The fast model decides: it\'s for Starfall, act, here are 5 steps.', plan)
        def step1(t):
            screen = Image.blend(self.blurred, b['search'], ease(t / .6))
            note = f'Step 1/5 · {PLAN[0]}' if t < 1.0 else 'Switched to the open YouTube tab'
            return (compose(screen, state='acting', phase=int(t * 14), note=note), self.cam(home_cam, full, t),
                    '"Open YouTube" is a known command: no model call, 0.4 s.', 0)

        def pointer_step(screen, start, point, number, done_text, cap, cam_to, from_cam, top=False):
            def scene(t):
                k = ease((t - .5) / 1.0)
                p = (start[0] + (point[0] - start[0]) * k, start[1] + (point[1] - start[1]) * k)
                note = f'Step {number}/5 · {PLAN[number - 1]}' if t < 3.4 else done_text
                return (compose(screen, star=near(*point), phase=int(t * 14), note=note, pointer=p),
                        self.cam(from_cam, cam_to, t), cap, number - 1 if t < 3.4 else number, *(['top'] if top else []))
            return scene

        search_cam, channel_cam, like_cam = (980, 330, 1280), (1150, 360, 1280), (820, 760, 1280)
        step2 = pointer_step(b['search'], (1500, 600), SEARCH_BOX, 2, 'YouTube search results for MrBeast are on screen.',
                             'Each step: look at the screen, act, check. The pointer goes where you would click.',
                             search_cam, full)
        step3 = pointer_step(b['results'], SEARCH_BOX, CHANNEL, 3, "MrBeast's YouTube channel is open.",
                             'It clicks the channel in YouTube\'s own results, not Google\'s.', channel_cam, search_cam)

        def step3_in(t):  # results arrive
            screen = Image.blend(b['search'], b['results'], ease(t / .5))
            return (compose(screen, star=near(*SEARCH_BOX), phase=int(t * 14),
                            note='YouTube search results for MrBeast are on screen.', pointer=SEARCH_BOX),
                    search_cam, 'Each step: look at the screen, act, check. The pointer goes where you would click.', 2)
        def step4(t):
            screen = Image.blend(b['results'], b['video'], ease((t - 1.2) / .8))
            note = f'Step 4/5 · {PLAN[3]}' if t < 2.6 else 'MrBeast\'s latest video, “I Recreated Video Games In Real Life,” is open and playing.'
            return (compose(screen, star=near(*CHANNEL), phase=int(t * 14), note=note, pointer=CHANNEL),
                    self.cam(channel_cam, full, t), 'Channel → Videos → the latest one (scrolls, looks, clicks).', 3 if t < 2.6 else 4)
        step5 = pointer_step(b['video'], CHANNEL, LIKE, 5, 'Liked MrBeast\'s video, “I Recreated Video Games In Real Life.”',
                             'Last step: the Like button. Done.', like_cam, full, top=True)
        def finished(t):
            return (compose(b['video'], star=near(*LIKE), state='listening', phase=int(t * 14), glow=False,
                            note='Liked MrBeast\'s video, “I Recreated Video Games In Real Life.”'),
                    like_cam, '5 steps, 41 s. Nothing is kept. Click the star to stop.', None, 'top')
        def end(t):return self.card('Starfall', ['github.com/starsailor2/STARFALL', 'Windows 10/11 · MIT'], t), None, '', None
        self.scenes = [(3.0, title), (4.0, listening), (3.2, thinking), (2.2, step1), (4.2, step2), (0.8, step3_in),
                       (4.4, step3), (4.0, step4), (4.4, step5), (3.2, finished), (3.0, end)]
        return self


def video(base):
    ffmpeg = shutil.which('ffmpeg')
    if not ffmpeg:print('ffmpeg not found: skipping the video'); return
    with tempfile.TemporaryDirectory() as folder:
        folder = Path(folder)
        demo = Demo(base).build()
        demo.render(folder)
        mp4 = ASSETS / 'demo.mp4'
        subprocess.run([ffmpeg, '-y', '-loglevel', 'error', '-framerate', str(demo.FPS), '-i', str(folder / '%05d.png'),
                        '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-crf', '23', '-preset', 'slow',
                        '-movflags', '+faststart', str(mp4)], check=True)
        subprocess.run([ffmpeg, '-y', '-loglevel', 'error', '-ss', '14', '-i', str(mp4), '-frames:v', '1',
                        str(ASSETS / 'demo-poster.jpg')], check=True)


if __name__ == '__main__':
    (ASSETS / 'screens').mkdir(parents=True, exist_ok=True)
    base = screens()
    banner(); star_states(); moments(base); live_session(); hearing_chart()
    print('pictures done')
    if '--no-video' not in sys.argv:video(base); print('video done')
