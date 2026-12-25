"""The brain's side of Starfall's native face (face/, starfall-face.exe).

In face mode the face process starts this app with `--face` and draws the star, its states, the notes, the
approval card and the screen glow itself, at 60 fps, and the motion layer: the real pointer's trail, what it aims at,
drawings and answer cards anywhere on screen (motion.py). This module stands in for hud.Hud and glow.ControlGlow with
the same methods the app already calls, keeps the same bookkeeping (what the note says, the open approval) and
sends the face what to show, one JSON object per line on stdout. What you do comes back on stdin:
{"type": "toggle"}, {"type": "emergency_stop"}, {"type": "face_answer", "id", "value"}, {"type": "face_menu", "item"}.
"""
import json
import os
import sys
import threading
import time

from hud import QUIET_CAPTIONS, plain
from motion import MOTION, draw_message, reading_seconds, wants_card
from progress import plain_checklist


class FaceLink:
    """JSON lines to the face on stdout, from the face on stdin (into the app's event queue)."""

    def __init__(self, events, inp=None, out=None):
        if out is None:
            # Keep the protocol away from stray prints: the real stdout is only ours.
            out = os.fdopen(os.dup(sys.stdout.fileno()), 'w', encoding='utf-8', buffering=1)
            sys.stdout = sys.stderr
        self.out = out
        self.inp = inp if inp is not None else open(sys.stdin.fileno(), encoding='utf-8', closefd=False)
        self.events = events
        self.lock = threading.Lock()
        self.closed = False

    def start(self, on_exit='face_exited'):
        def read():
            for line in self.inp:
                try:item = json.loads(line)
                except ValueError:continue
                if isinstance(item, dict):self.events.put(item)
            self.events.put({'type': on_exit})  # the face closed: the app ends too
        threading.Thread(target=read, daemon=True).start()
        return self

    def send(self, message):
        if self.closed:return False
        try:
            with self.lock:
                self.out.write(json.dumps(message) + '\n'); self.out.flush()
            return True
        except (OSError, ValueError):
            self.closed = True
            return False


class RemoteHud:
    """hud.Hud's interface; the face draws. Approvals time out in the face, which then answers "no"."""
    size = 58

    def __init__(self, link):
        self.link = link
        self.is_open = False
        self.state = 'idle'; self.step = None; self.level = 0; self.busy = False; self.muted = False
        self.see_screen = True; self.controlling = False
        self.caption_text = ''; self.note_text = ''; self.note_until = 0
        self.card_text = ''; self.card_kind = 'answer'; self.card_done_at = None
        self.approval = None; self.asks = 0
        self.answers = 0; self.answer_id = None; self.drawn = False

    # ---- lifecycle ---------------------------------------------------------------------------
    def open(self, start=None):
        if self.is_open:return
        self.is_open = True
        self.link.send({'t': 'open', 'from_button': start is not None})
        self.link.send({'t': 'state', 'state': self.state, 'step': self.step})

    def close(self):
        self.is_open = False
        self.approval = None; self.note_text = ''; self.caption_text = ''
        self.answer_hide()
        if self.drawn:self.drawn = False; self.link.send({'t': 'draw', 'type': 'draw', 'verb': 'clear', 'args': {}})
        self.link.send({'t': 'close'})

    # ---- state -------------------------------------------------------------------------------
    def set_state(self, state):
        state = 'working' if state == 'acting' else state
        if state != self.state:
            self.state = state
            self.link.send({'t': 'state', 'state': state, 'step': self.step})

    def set_step(self, step):
        if step != self.step:
            self.step = step
            self.link.send({'t': 'state', 'state': self.state, 'step': step})

    def set_level(self, level):
        level = max(0, min(100, level))
        if abs(level - self.level) >= 3:
            self.level = level
            self.link.send({'t': 'level', 'level': level})

    def set_busy(self, busy):
        self.busy = busy
        if not busy and not self.card_done_at:self.note_until = min(self.note_until, time.monotonic() + 4)
        self.link.send({'t': 'busy', 'busy': busy})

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

    # ---- the note ----------------------------------------------------------------------------
    def progress(self, rows):
        self.card_done_at = None
        self.answer_hide()
        self.caption_text = self.note_text = plain_checklist(rows)
        self.note_until = time.monotonic() + 30
        if self.is_open:
            self.link.send({'t': 'note', 'text': self.note_text, 'rows': rows, 'seconds': 30, 'hold': False})

    def say(self, text, seconds, error=False):
        lines = text.splitlines()
        if len(lines) > 9:text = '\n'.join(lines[:9]) + '\n…'
        if len(text) > 520:text = text[:517].rstrip() + '…'
        self.note_text = text
        self.note_until = time.monotonic() + seconds
        if self.is_open:
            self.link.send({'t': 'note', 'text': text, 'seconds': seconds, 'error': error,
                            'hold': bool(self.card_done_at)})

    def hide_note(self):
        self.note_text = ''; self.note_until = 0
        self.link.send({'t': 'note_hide'})

    # ---- answers -----------------------------------------------------------------------------
    def card_begin(self, kind='answer'):
        self.card_kind = kind; self.card_text = ''; self.card_done_at = None; self.approval = None
        self.answer_hide()

    def card_stream(self, text, at=None):
        """An answer arriving: in the note while it is short, then as an answer card (at: where the work is)."""
        self.card_text = text
        if wants_card(text):self.answer(text, at, seconds=60)
        else:self.say(plain(text), 60)

    def card_done(self, text, kind='answer', at=None):
        self.card_kind = kind; self.card_text = text; self.card_done_at = time.monotonic()
        seconds = reading_seconds(text)
        if wants_card(text):
            self.answer(text, at, kind, seconds=seconds)
            self.note_until = time.monotonic() + seconds  # captions wait while the answer is read
        else:
            self.answer_hide()
            self.say(plain(text), min(40, seconds), error=kind == 'error')

    def dismiss_card(self):
        approval = self.approval
        self.card_done_at = None; self.card_text = ''; self.approval = None
        if approval:self.link.send({'t': 'ask_close', 'id': approval['id']})
        self.answer_hide()
        self.hide_note()

    def answer(self, text, at=None, kind='answer', keep=False, seconds=None):
        """An answer card anywhere on screen (markdown, tables too): at [x, y] screen pixels, or beside the star.
        The same card is updated while the answer streams."""
        if not self.is_open:return
        if self.answer_id is None:
            self.answers += 1; self.answer_id = f'ans-{self.answers}'
            if self.note_text:self.hide_note()  # the card takes over from the note
        self.link.send({'t': 'answer', 'type': 'answer', 'id': self.answer_id, 'text': text,
                        'at': [round(at[0]), round(at[1])] if at else None, 'kind': kind, 'keep': keep,
                        'seconds': round(seconds if seconds else reading_seconds(text), 1)})

    def answer_hide(self):
        ident, self.answer_id = self.answer_id, None
        if ident:self.link.send({'t': 'answer_hide', 'type': 'answer_hide', 'id': ident})

    # ---- the motion layer and drawings -----------------------------------------------------------
    def motion(self, kind, **data):
        """glide / aim / act / typing / pilot_end from the desktop worker: sent on at once, from any thread
        (the worker's reader), so the face moves with the real pointer."""
        if kind not in MOTION or not self.is_open:return
        data.pop('req', None); data.pop('_run_id', None)
        self.link.send({'t': kind, 'type': kind, **data})

    def draw(self, event):
        """A drawing from the worker (`box`, `arrow`, `point`, `clear`...), in screen pixels for the face."""
        message = draw_message(event)
        if not message or not self.is_open:return
        self.drawn = message['verb'] != 'clear' and (self.drawn or message['verb'] != 'erase')
        self.link.send({'t': 'draw', **message})

    def ask(self, summary, reason, answer, timeout_s=55, title='Allow this action?', voice=True):
        """The one clickable thing: Allow / Cancel, beside the star. answer(bool) is called once."""
        self.card_begin('approval')
        self.asks += 1
        self.approval = {'answer': answer, 'id': self.asks, 'deadline': time.monotonic() + timeout_s, 'voice': voice}
        self.card_text = f'**{title}**\n{summary}\n{reason}'.strip()
        self.note_text = ''
        self.link.send({'t': 'ask', 'id': self.asks, 'title': title, 'summary': summary, 'reason': reason,
                        'voice': voice, 'timeout_s': timeout_s})

    def answer_approval(self, value):
        approval, self.approval = self.approval, None
        if approval:
            self.link.send({'t': 'ask_close', 'id': approval['id']})
            self.card_text = ''; approval['answer'](value)

    def face_answer(self, ask_id, value):
        """Allow / Cancel clicked in the face (or its timeout): only for the approval still open."""
        if self.approval and self.approval['id'] == ask_id:self.answer_approval(bool(value))

    # ---- where the star goes -----------------------------------------------------------------
    def fly_to(self, x, y, duration=.25):
        """Starfall is about to act at (x, y) (screen pixels): the face rests the star near it, never on it."""
        self.set_state('acting')
        self.link.send({'t': 'near', 'x': x, 'y': y})


class RemoteGlow:
    """glow.ControlGlow's interface: the face blooms, holds and fades the glow round the screen."""

    def __init__(self, link):self.link = link; self.on = False

    def show(self):self.on = True; self.link.send({'t': 'glow', 'on': True})

    def hide(self):
        if self.on:self.on = False; self.link.send({'t': 'glow', 'on': False})

    def close(self):self.hide()
