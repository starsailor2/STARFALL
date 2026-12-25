"""The motion layer: what the brain tells the face so you can see what Starfall does with your real pointer.

Pure functions shared by the desktop worker (engine Python) and the app (Starfall's venv). Everything here turns
the worker's screenshot coordinates into physical screen pixels on the virtual desktop (what GetCursorPos returns
in a DPI-aware process), names the thing about to be clicked or typed into, and keeps secrets off the screen.

Messages (worker -> app -> face, JSON lines; docs/ARCHITECTURE.md section 2 and 9):
    glide      {"to": [x, y], "ms": N}                     the pointer starts a visible glide
    aim        {"at": [x, y], "rect": [l, t, r, b] | None, "verb": ..., "label": ...}  before an action
    act        {"verb": ..., "at": [x, y] | None}          right after the action was posted
    typing     {"text": ...}                               while typing ("•••" for a password field)
    pilot_end  {}                                          a drive run ended
"""
import re

MOTION = ('glide', 'aim', 'act', 'typing', 'pilot_end')
LABEL_CHARS = 40
TYPING_CHARS = 200
HIDDEN = '•••'
# A field whose name asks for one of these never shows what is typed into it.
SECRET = re.compile(r'pass(?:word|code|phrase|wd)|\bpin\b|\botp\b|one[- ]time|verification code|security code|'
                    r'\bcvv\b|\bcvc\b|\bcard number\b|secret|\b2fa\b', re.I)
KEYS = {'control': 'Ctrl', 'ctrl': 'Ctrl', 'shift': 'Shift', 'option': 'Alt', 'alt': 'Alt', 'cmd': 'Win',
        'command': 'Win', 'win': 'Win', 'return': 'Enter', 'enter': 'Enter', 'escape': 'Esc', 'esc': 'Esc',
        'delete': 'Delete', 'forwarddelete': 'Delete', 'backspace': 'Backspace', 'tab': 'Tab', 'space': 'Space',
        'pageup': 'Page Up', 'pagedown': 'Page Down', 'up': 'Up', 'down': 'Down', 'left': 'Left', 'right': 'Right',
        'home': 'Home', 'end': 'End', 'fn': 'Fn'}
# What an action is called when nothing on screen names its target.
PLAIN = {'click': 'Click', 'right': 'Right-click', 'double': 'Double-click', 'drag': 'Drag', 'scroll': 'Scroll',
         'type': 'Typing', 'press': 'Key', 'open': 'Open'}
CARD_CHARS = 110  # answers longer than this (or with several lines, or a table) become an answer card


def cap(text, limit=LABEL_CHARS):
    """One line, at most `limit` characters."""
    text = ' '.join(str(text or '').split())
    return text if len(text) <= limit else text[:limit - 1].rstrip() + '\u2026'


def is_secret(*names):
    return any(name and SECRET.search(str(name)) for name in names)


def typing_text(text, secret=False):
    return HIDDEN if secret else cap(text, TYPING_CHARS)


def key_label(keys):
    """('control', 't') -> 'Ctrl+T'; ('return',) -> 'Enter'."""
    out = []
    for key in keys or ():
        key = str(key).lower()
        out.append(KEYS.get(key) or (key.upper() if len(key) == 1 else key[:1].upper() + key[1:]))
    return '+'.join(out) or PLAIN['press']


def scroll_label(dy, dx=0):
    if dy:return 'Scroll down' if dy > 0 else 'Scroll up'
    if dx:return 'Scroll right' if dx > 0 else 'Scroll left'
    return PLAIN['scroll']


# ---- screenshot pixels -> physical screen pixels -----------------------------------------------------
def _scale(width, height, display):
    d = display or {}
    w, h = max(1, width or 1), max(1, height or 1)
    return (float(d.get('x', 0)), float(d.get('y', 0)),
            float(d.get('width_pt', w)) / w, float(d.get('height_pt', h)) / h)


def to_screen(x, y, width, height, display):
    """A screenshot pixel (of a frame `width` x `height` of `display`) -> [x, y] screen pixels."""
    ox, oy, sx, sy = _scale(width, height, display)
    return [round(ox + x * sx), round(oy + y * sy)]


def rect_to_screen(x, y, w, h, width, height, display):
    """A screenshot rectangle (left, top, width, height) -> [l, t, r, b] screen pixels."""
    ox, oy, sx, sy = _scale(width, height, display)
    return [round(ox + x * sx), round(oy + y * sy), round(ox + (x + w) * sx), round(oy + (y + h) * sy)]


def centre(rect):
    return [round((rect[0] + rect[2]) / 2), round((rect[1] + rect[3]) / 2)]


# ---- naming the target -----------------------------------------------------------------------------
def control_at(controls, x, y, reach=36):
    """The named control under screen point (x, y), the smallest one if several hold it; else the nearest
    named one whose edge is within `reach` px. controls: dicts with 'name' and 'rect' [l, t, r, b] (screen px),
    optionally 'password'. Returns the control or None."""
    best, best_key = None, None
    for c in controls or ():
        rect, name = c.get('rect'), ' '.join(str(c.get('name') or '').split())
        if not name or not rect or len(rect) != 4 or rect[2] <= rect[0] or rect[3] <= rect[1]:continue
        dx = max(rect[0] - x, 0, x - rect[2]); dy = max(rect[1] - y, 0, y - rect[3])
        gap = (dx * dx + dy * dy) ** .5
        if gap > reach:continue
        key = (gap > 0, gap, (rect[2] - rect[0]) * (rect[3] - rect[1]))
        if best_key is None or key < best_key:best, best_key = c, key
    return best


def aim_label(control=None, fallback=''):
    """The target's human name, or the plain name of the action; never a password field's content."""
    if control:
        name = cap(control.get('name'))
        if control.get('password') and not is_secret(name):name = cap(f'{name} (password)')
        return name
    return cap(fallback)


# ---- drawings -> the face ---------------------------------------------------------------------------
POINT_KEYS = (('x', 'y'), ('x1', 'y1'), ('x2', 'y2'))


def draw_message(event):
    """The worker's `drawing` event (screenshot pixels) -> the face's draw message in screen pixels:
    {"type": "draw", "verb", "args", "id", "keep", "color"}."""
    verb = event.get('verb')
    if not verb:return None
    width, height, display = event.get('width', 1280), event.get('height', 720), event.get('display')
    ox, oy, sx, sy = _scale(width, height, display)
    mean = (sx + sy) / 2
    args = dict(event.get('args') or {})
    ident, keep, color = args.pop('id', None), bool(args.pop('keep', False)), args.pop('color', None)
    for kx, ky in POINT_KEYS:
        if kx in args and ky in args:
            args[kx], args[ky] = round(ox + args[kx] * sx), round(oy + args[ky] * sy)
    if 'w' in args:args['w'] = round(args['w'] * sx)
    if 'h' in args:args['h'] = round(args['h'] * sy)
    if 'r' in args:args['r'] = round(args['r'] * mean)
    if 'pts' in args:args['pts'] = [[round(ox + px * sx), round(oy + py * sy)] for px, py in args['pts']]
    if 'moves' in args:args['moves'] = [[round(dx * sx), round(dy * sy)] for dx, dy in args['moves']]
    if 'width' in args:args['width'] = round(args['width'] * mean, 1)
    if isinstance(args.get('speed'), (int, float)):args['speed'] = round(args['speed'] * mean)
    for key in ('element', 'table', 'el'):args.pop(key, None)
    return {'type': 'draw', 'verb': verb, 'args': args, 'id': ident, 'keep': keep, 'color': color}


def element_shape(verb, args):
    """An element drawing (`box #N`, `point #N`, ...) as the same shape at the element's frame (screenshot px).
    Returns (verb, args) or None when the element has no frame."""
    el = args.get('element') or {}
    if not all(k in el for k in ('x', 'y')):return None
    x, y, w, h = el['x'], el['y'], el.get('w', 0), el.get('h', 0)
    cx, cy = x + w // 2, y + h // 2
    shape = verb[3:] if verb.startswith('el_') else verb
    out = {k: v for k, v in args.items() if k not in ('element', 'table', 'el')}
    if shape in ('box', 'highlight', 'ellipse'):out.update(x=x, y=y, w=w, h=h)
    elif shape == 'circle':out.update(x=cx, y=cy, r=max(w, h) // 2 + 6)
    elif shape == 'arrow':out.update(x1=max(0, x - 90), y1=cy + 60, x2=max(0, x - 6), y2=cy)
    elif shape in ('point', 'step', 'answer'):out.update(x=cx, y=cy)
    elif shape in ('label', 'card'):out.update(x=x, y=y + h + 6)
    else:return None
    return shape, out


# ---- answers ----------------------------------------------------------------------------------------
def wants_card(text):
    """An answer longer than a short caption (several lines, a table, or more than about two lines of words)
    is shown as an answer card where the work is; a short one stays in the note beside the star."""
    text = str(text or '').strip()
    if not text:return False
    lines = [line for line in text.splitlines() if line.strip()]
    return len(text) > CARD_CHARS or len(lines) > 2 or any(line.count('|') >= 2 for line in lines)


def reading_seconds(text):
    return min(60, max(6, 3 + len(str(text).split()) * .3))
