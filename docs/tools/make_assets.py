"""Make the README's pictures from Starfall's own artwork code.

    .venv\\Scripts\\python.exe docs\\tools\\make_assets.py [--face path\\to\\starfall-face.exe]

The star, its labels, the button, the step checklist, the pointer's target brackets and chips, the answer card and
the approval card are drawn by the native face itself: `starfall-face.exe --render <folder>` (face/src/render.rs)
writes every piece of its artwork to PNG files, and this script only lays those files out on a dark backdrop.
Starfall's windows are excluded from screen capture (SetWindowDisplayAffinity in face/src/win.rs), so no
screenshot could show them.

The face used is the newer of face/target/release/starfall-face.exe and desktop/starfall-face.exe, unless --face
names one. It has to be built from a render.rs that writes the @2x and @8x files (cargo build --release in face\\).

live-session.png and hearing-bench.png are drawn here from a real session log and the hearing bench's results.
"""
from pathlib import Path
import random
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'desktop'))
from PIL import Image, ImageDraw, ImageFilter, ImageFont  # noqa: E402

import hud  # noqa: E402  (the colours of live-session.png and hearing-bench.png)

ASSETS = ROOT / 'docs/assets'
FONTS = 'C:/Windows/Fonts/'
# the face's palette (face/src/art.rs)
ACCENT, DEEP, BG, PANEL = (244, 180, 126), (233, 141, 84), (23, 23, 27), (38, 38, 44)
BORDER, TEXT, MUTED, DIM = (52, 52, 60), (238, 236, 232), (194, 193, 203), (171, 169, 181)
PHASE_S = 0.84               # one breath / one turn of the floating star (face/src/app.rs)


def font(name, size):return ImageFont.truetype(FONTS + name, size)
def rgb(hex_colour):return tuple(int(hex_colour[i:i + 2], 16) for i in (1, 3, 5))


UI, SEMI, MONO = (lambda s: font('segoeui.ttf', s)), (lambda s: font('seguisb.ttf', s)), (lambda s: font('consola.ttf', s))


# ---- the face's own artwork ----------------------------------------------------------------------------
def face_exe():
    if '--face' in sys.argv:return Path(sys.argv[sys.argv.index('--face') + 1])
    found = [p for p in (ROOT / 'face/target/release/starfall-face.exe', ROOT / 'desktop/starfall-face.exe') if p.exists()]
    if not found:sys.exit('starfall-face.exe not found: run cargo build --release in face\\ (from PowerShell)')
    return max(found, key=lambda p: p.stat().st_mtime)


def render(folder):
    """Every piece of the face's artwork as PNG files in `folder`; returns a loader by file name."""
    exe = face_exe()
    subprocess.run([str(exe), '--render', str(folder)], check=True, capture_output=True)
    if not (folder / 'star-listening-0@8x.png').exists():
        sys.exit(f'{exe} draws no @2x/@8x artwork: it is older than face/src/render.rs, rebuild it')
    return lambda name: Image.open(folder / name).convert('RGBA')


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


def pill(draw, x, y, label, f, pad=18, h=40):
    w = int(f.getlength(label)) + 2 * pad
    draw.rounded_rectangle((x, y, x + w, y + h), h // 2, outline=ACCENT, width=2)
    draw.text((x + w / 2, y + h / 2), label, font=f, fill=TEXT, anchor='mm')
    return x + w


def banner(art):
    """The floating star (listening, at the top of its breath), drawn by the face at 8x."""
    W, H = 1600, 520
    image = starfield(W, H, clear=(540, 100, 1580, 430))
    image = glow_spot(image, 300, 260, 230, DEEP, 70)
    star = art('star-listening-0@8x.png')
    image.alpha_composite(star, (300 - star.width // 2, 260 - star.height // 2))
    draw = ImageDraw.Draw(image)
    draw.text((560, 120), 'Starfall', font=SEMI(124), fill=TEXT)
    draw.text((566, 288), 'Talk to your Windows PC. Watch it do the work.', font=UI(38), fill=MUTED)
    x = 566
    for label in ('Speech stays on your PC', 'Plans in steps', 'Moves the real pointer', 'Asks before risky actions'):
        x = pill(draw, x, 370, label, UI(21)) + 12
    image.convert('RGB').save(ASSETS / 'banner.png', optimize=True)


def star_states(art):
    """The floating star in its six states with their labels, and the button, at 2x; animated through 4 frames."""
    W, H = 2000, 800
    states = [('ready', 0, 'a bright breath as it starts'), ('listening', 0, 'a slow warm breath'),
              ('hearing', 9, 'rings follow your voice'), ('thinking', 0, 'cool blue, dots circle'),
              ('working', 0, 'an arc turns'), ('idle', 0, 'dim and still')]
    buttons = [('idle', 'Ready', 'click it or press Ctrl+Space'), ('listening', 'Session on', 'a warm ring'),
               ('working', 'Working', 'a deeper ring')]
    notes = [('Click-through', 'clicks reach the app behind the star'),
             ('Never takes focus', 'your typing stays where it is'),
             ('Not in screenshots', 'Windows leaves it out of every capture,\nso the model never sees or clicks it')]
    base = Image.new('RGBA', (W, H), BG + (255,))
    draw = ImageDraw.Draw(base)
    draw.text((60, 44), 'THE FLOATING STAR  ·  during a session, beside your work', font=SEMI(30), fill=DIM)
    cell = (W - 120) // len(states)
    for i, (_, _, hint) in enumerate(states):
        draw.text((60 + cell * i + cell // 2, 330), hint, font=UI(27), fill=MUTED, anchor='mm')
    draw.line((60, 396, W - 60, 396), fill=BORDER, width=2)
    draw.text((60, 436), 'THE BUTTON  ·  bottom right, always there', font=SEMI(30), fill=DIM)
    for i, (name, title, hint) in enumerate(buttons):
        cx = 200 + i * 400
        b = art(f'button-{name}@2x.png')
        base.alpha_composite(b, (cx - b.width // 2, 500))
        draw.text((cx, 672), title, font=SEMI(32), fill=TEXT, anchor='mm')
        draw.text((cx, 714), hint, font=UI(27), fill=MUTED, anchor='mm')
    for i, (title, text) in enumerate(notes):
        y = 470 + i * 96
        draw.text((1290, y), title, font=SEMI(30), fill=TEXT)
        draw.multiline_text((1290, y + 38), text, font=UI(26), fill=MUTED, spacing=4)
    frames = []
    for f in range(4):
        image = base.copy()
        for i, (state, voice, _) in enumerate(states):
            p = art(f'presence-{state}-{voice}-{f}@2x.png')
            image.alpha_composite(p, (60 + cell * i + (cell - p.width) // 2, 112))
        frames.append(image.convert('RGB'))
    # one palette for all frames, no dithering: flat backdrop, smooth glows, small file
    sheet = Image.new('RGB', (W, H * len(frames)))
    for i, frame in enumerate(frames):sheet.paste(frame, (0, H * i))
    palette = sheet.quantize(256, method=Image.Quantize.MEDIANCUT)
    frames = [frame.quantize(palette=palette, dither=Image.Dither.NONE) for frame in frames]
    frames[0].save(ASSETS / 'star-states.gif', save_all=True, append_images=frames[1:],
                   duration=int(PHASE_S * 1000 / len(frames)), loop=0, optimize=True)


def moments(art):
    """Five things the face draws during a task, at their real size (1920 x 1080 at 125 %)."""
    page = lambda name: art(name).crop((96, 58, 616, 196))    # the target and its chip on render.rs's sample page
    left = [('The plan: done, now, next', art('steps.png')),
            ('The answer, in a card beside the pointer', art('pilot-answer-card.png'))]
    right = [('Where it is about to click', page('pilot-aim.png')),
             ('What it types, as it types', page('pilot-typing.png')),
             ('Not sure? It asks first: say yes, or click Allow', art('card.png'))]
    gap, label_h, pad = 26, 34, 28
    # each piece's body (its opaque part), so a card's soft shadow hangs outside the alignment
    body = lambda image: image.getchannel('A').point(lambda a: 255 if a > 200 else 0).getbbox()
    size = lambda image: (body(image)[2] - body(image)[0], body(image)[3] - body(image)[1])
    lw = max(size(image)[0] for _, image in left)
    rw = max(size(image)[0] for _, image in right)
    column_h = lambda col: sum(label_h + size(image)[1] for _, image in col) + gap * (len(col) - 1)
    W = pad + lw + 2 * gap + rw + pad
    H = pad + max(column_h(left), column_h(right)) + 56
    sheet = Image.new('RGBA', (W, H), BG + (255,))
    draw = ImageDraw.Draw(sheet)
    for x, col in ((pad, left), (pad + lw + 2 * gap, right)):
        y = pad
        for label, image in col:
            draw.text((x, y), label, font=SEMI(17), fill=TEXT)
            y += label_h
            l, t, r, b = body(image)
            sheet.alpha_composite(image, (x - l, y - t))
            if image.getpixel((0, 0))[3] == 255:   # a piece of page: frame it
                draw.rectangle((x - 1, y - 1, x + image.width, y + image.height), outline=BORDER)
            y += b - t + gap
    draw.text((pad, H - 36), 'Drawn by Starfall\'s face (starfall-face --render). The page, the plan and the prices '
              'are examples.', font=UI(15), fill=DIM)
    sheet.convert('RGB').save(ASSETS / 'ui-moments.png', optimize=True)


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
              fill=rgb(hud.MUTED), anchor='mm')
    for i, line in enumerate(lines):
        y = 62 + i * lh
        if line.startswith('==='):draw.text((24, y), line, font=fb, fill=rgb(hud.ACCENT)); continue
        if line.startswith('---') or line.startswith('sentences') or line.startswith('words'):
            draw.text((24, y), line, font=fb if line.startswith('---') else f, fill=rgb(hud.TEXT)); continue
        if 'not your voice' in line:draw.text((24, y), line, font=f, fill=(255, 133, 120)); continue
        if '→' in line:draw.text((24, y), line, font=f, fill=rgb(hud.MUTED)); continue
        if 'you said' in line:
            head, quote, tail = line.partition('“')
            said, _, rest = tail.partition('”')
            x = 24
            for part, colour, face in ((head + '“', hud.TEXT, f), (said, hud.ACCENT, fb), ('”' + rest, hud.MUTED, f)):
                draw.text((x, y), part, font=face, fill=rgb(colour)); x += face.getlength(part)
            continue
        draw.text((24, y), line, font=f, fill=rgb(hud.TEXT))
    image.save(ASSETS / 'live-session.png', optimize=True)


def hearing_chart():
    """Words heard right on the author's 41 recorded lines, clean and with noise mixed in (noise_bench.py)."""
    rows = [('Clean', 97.9, '18/19'), ('Fan, 20 dB', 93.7, '16/19'), ('Hiss, 20 dB', 91.6, '13/19'),
            ('Fan, 10 dB', 84.7, '11/19'), ('Hiss, 10 dB', 59.5, '6/19'), ('Other voices, 20 dB', 46.8, '4/19'),
            ('Other voices, 10 dB', 0.5, '0/19')]
    W, H = 1400, 640
    image = Image.new('RGB', (W, H), rgb(hud.BG))
    draw = ImageDraw.Draw(image)
    draw.text((40, 30), 'How well it hears: the live pipeline on 41 recorded lines', font=SEMI(28), fill=rgb(hud.TEXT))
    draw.text((40, 72), 'Share of words heard right, clean and with noise mixed in. Parakeet on a 2-core laptop CPU, '
                        'hearing/noise_bench.py.', font=UI(18), fill=rgb(hud.MUTED))
    tiles = [('19/19', 'short commands exact'), ('21/21', 'names (LinkedIn, MrBeast…)'), ('0.78 s', 'median, words ready'),
             ('0', 'phantom sentences from noise')]
    for i, (big, small) in enumerate(tiles):
        x = 40 + i * 335
        draw.rounded_rectangle((x, 116, x + 315, 206), 12, fill=rgb(hud.PANEL))
        draw.text((x + 22, 126), big, font=SEMI(38), fill=rgb(hud.TEXT))
        draw.text((x + 22, 176), small, font=UI(17), fill=rgb(hud.MUTED))
    left, right, top, bar_h, step = 300, W - 290, 250, 22, 48
    for v in (0, 25, 50, 75, 100):
        x = left + (right - left) * v / 100
        draw.line((x, top - 10, x, top + step * len(rows) - 14), fill=rgb(hud.BORDER), width=1)
        draw.text((x, top + step * len(rows) - 4), f'{v}%', font=UI(15), fill=rgb(hud.DIM), anchor='mt')
    for i, (label, value, commands) in enumerate(rows):
        y = top + i * step
        draw.text((left - 18, y + bar_h / 2), label, font=UI(18), fill=rgb(hud.TEXT), anchor='rm')
        end = left + (right - left) * value / 100
        if end - left >= 8:draw.rounded_rectangle((left, y, end, y + bar_h), 4, fill=rgb(hud.ACCENT))
        else:draw.rectangle((left, y, left + 2, y + bar_h), fill=rgb(hud.ACCENT))
        draw.text((end + 10, y + bar_h / 2), f'{value:.1f}%', font=SEMI(17), fill=rgb(hud.TEXT), anchor='lm')
        draw.text((W - 40, y + bar_h / 2), f'{commands} commands', font=UI(15), fill=rgb(hud.MUTED), anchor='rm')
    image.save(ASSETS / 'hearing-bench.png', optimize=True)


if __name__ == '__main__':
    folder = Path(tempfile.mkdtemp(prefix='starfall-face-'))
    try:
        art = render(folder)
        banner(art); star_states(art); moments(art)
        shutil.copyfile(folder / 'steps.png', ASSETS / 'step-checklist.png')   # STARFALL-GUIDE.md
    finally:
        shutil.rmtree(folder, ignore_errors=True)
    live_session(); hearing_chart()
    print('pictures done')
