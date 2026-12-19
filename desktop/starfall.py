"""Starfall: click the star, talk, watch it work.

The only things on screen are the star, a one-line status bar and answer cards (hud.py),
the control glow and cursor (glow.py), and drawings when it points something out (overlay.py).
Two background workers do the work: a chat worker (transcription, understanding, answers)
and a desktop worker (seeing the screen and acting). Nothing said or done is stored.
"""
import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
import queue
from collections import deque
import re
import subprocess
import sys
import threading
import time
import tkinter as tk
from tkinter import messagebox, ttk
import uuid

from audio_devices import default_input_name, recording_devices
from glow import ControlGlow
from hud import Hud, exclude_from_capture, style
from live_voice import chat_command, live_intent, normalized
import providers as models
from session_router import addressed, browser_request, depth as request_depth, local_answer, route, strip_wake

ROOT = Path(__file__).resolve().parents[1]
STATE = ROOT / 'state'
STATE.mkdir(exist_ok=True)
HEARING_PYTHON = ROOT / '.venv/Scripts/python.exe'  # setup.ps1 creates it
OPEN_REQUEST = STATE / 'starfall-open.request'
PYTHON = ROOT / 'runtime/PFiles64/Freefall/brain/python/python.exe'
NO_WINDOW = subprocess.CREATE_NO_WINDOW
BG, PANEL, BORDER, TEXT, MUTED, DIM, ACCENT = '#191919', '#242424', '#373737', '#eeece8', '#a6a29b', '#77746e', '#f4b47e'

DEFAULTS = {'fast_model': 'openai:gpt-6-luna', 'deep_model': 'chatgpt:default', 'input_device_name': '',
            'all_allowed': False}
API_VENDORS = ('openai', 'anthropic', 'gemini', 'openrouter')
YES = re.compile(r"^(?:yes|yeah|yep|yup|sure|ok|okay|go ahead|do it|play it|play|please|alright|go on|continue|confirm)\b", re.I)
# Sounds that are never requests on their own: ignored quietly.
FILLER = re.compile(r"(?:yes|yeah|yep|no|nope|ok|okay|hmm+|mm+|uh+|um+|ah+|oh|right|sure|thanks|thank you|nice|cool|wow|alright)")
# While a task runs, only a correction replaces it; anything else waits its turn.
CORRECTION = re.compile(r"^(?:no|nope|actually|instead|wait|sorry|not that|cancel that|scratch that)\b", re.I)
NO = re.compile(r"^(?:no|nope|nah|don'?t|do not|cancel|stop|not now|leave it|skip|never mind)\b", re.I)


def load_settings(path):
    settings = dict(DEFAULTS)
    try:
        settings.update(json.loads(Path(path).read_text(encoding='utf-8')))
    except (OSError, ValueError):
        pass
    return settings


class Starfall:
    def __init__(self, settings_path=STATE / 'settings.json', face=None):
        """face: a face_link.FaceLink when the native face (starfall-face.exe) draws the star; else Tk draws it."""
        self.face = face
        self.settings_path = Path(settings_path)
        self.settings = load_settings(self.settings_path)
        self.events = face.events if face else queue.Queue()  # the face's messages arrive in the same queue
        self.closed = False
        self.session = False
        self.takeover = False
        self.speech = False
        self.hearing = self.chat_worker = self.desktop_worker = None
        self.desktop_share = None
        self.runs = {}            # run id -> {'mode', 'text', 'request'}
        self.run_id = None        # the task in progress, until its worker has finished it
        self.task_depth = 'fast'
        self.pending = None       # (text, kind, depth) waiting for the current task to stop
        self.queue = []           # further requests said while a task runs ("then save it")
        self.plan = None          # a multi-step request being done step by step: goal, steps, index
        self.last_status = None
        self.pending_intent = {}
        self.utterances = deque()  # sentences waiting to be understood, in the order you said them
        self.hearing_ready = False
        self.awaiting_reply = None
        self.confirmation_id = None
        self.card_run = None
        self.last_request = ''
        self.messages = []        # this session's conversation, in memory only
        self.context = []         # this session's recent tasks, for the planner
        self.last_scroll = None
        self.last_target = 0
        self.last_toggle = 0
        self.threads = []

        self.root = tk.Tk()
        self.root.withdraw()
        self.root.title('Starfall')
        try:self.root.iconbitmap(str(ROOT / 'desktop/starfall.ico'))
        except tk.TclError:pass
        self.root.report_callback_exception = self.log_error
        style_ = ttk.Style(); style_.theme_use('clam')
        style_.configure('TCombobox', fieldbackground=PANEL, background=PANEL, foreground=TEXT, arrowcolor=MUTED)
        if self.face:  # the native face draws the button, the star, notes, approvals and the glow
            from face_link import RemoteGlow, RemoteHud
            self.star_state, self.star_hover = 'idle', False
            self.hud = RemoteHud(self.face)
            self.glow = RemoteGlow(self.face)
        else:
            self.build_star()
            self.hud = Hud(self.root, {'submit': self.session_submit})
            self.glow = ControlGlow(self.root)
        self.overlay = tk.Toplevel(self.root)
        self.overlay.overrideredirect(True)
        self.overlay.configure(bg='#010101')
        self.overlay.attributes('-transparentcolor', '#010101')
        self.overlay.attributes('-topmost', True)
        self.overlay_canvas = tk.Canvas(self.overlay, bg='#010101', highlightthickness=0)
        self.overlay_canvas.pack(fill='both', expand=True)
        self.overlay.withdraw()
        # Starfall's own windows never appear in the screenshots it sends.
        for window in (self.root, self.overlay):
            exclude_from_capture(window)
        try:self.open_request_mtime = OPEN_REQUEST.stat().st_mtime_ns  # an old request is not a click
        except OSError:self.open_request_mtime = 0
        if not self.face:  # the face has the hotkeys and Esc twice
            hotkeys = threading.Thread(target=self.hotkeys, daemon=True)
            self.threads.append(hotkeys); hotkeys.start()
        self.root.after(60, self.poll)
        self.root.after(180, self.track_focus)
        self.root.after(350, self.check_open_request)
        self.root.after(900, lambda: self.ensure_chat_worker())
        self.root.after(1500, lambda: self.ensure_hearing())  # the speech model loads in the background (about 4 s)

    def log_error(self, kind, value, trace):
        import traceback
        with open(STATE / 'starfall-error.log', 'a', encoding='utf-8') as log:
            log.write(time.strftime('%Y-%m-%d %H:%M:%S ') + ''.join(traceback.format_exception(kind, value, trace)))

    def save(self):
        tmp = self.settings_path.with_suffix('.tmp')
        tmp.write_text(json.dumps(self.settings, indent=2), encoding='utf-8')
        tmp.replace(self.settings_path)

    def slog(self, step, **data):
        """What was heard and decided, with timings, for tuning (hearing/live_report.py). Local only; on while
        settings.json has "session_log": true (the default during tuning); capped at 2 MB."""
        if not self.settings.get('session_log', True) and os.environ.get('STARFALL_SESSION_LOG') != '1':return
        path = self.settings_path.parent / 'session-log.jsonl'  # next to settings.json: state/ (tests: their own folder)
        try:
            if path.exists() and path.stat().st_size > 2_000_000:path.replace(path.with_suffix('.old.jsonl'))
            row = {'t': round(time.time(), 3), 'step': step, **data}
            with open(path, 'a', encoding='utf-8') as log:log.write(json.dumps(row, ensure_ascii=False) + '\n')
        except OSError:pass

    # ---- the star ------------------------------------------------------------
    def build_star(self):
        """The star: a smooth image with real transparency (layered.py), drawn once per look."""
        import layered
        self.star_frames = {(state, hover): layered.Frame(layered.star(state, hover))
                            for state in ('idle', 'listening', 'working') for hover in (False, True)}
        self.star_window = layered.LayeredWindow(self.root)
        self.star = self.star_window.window
        self.star_state, self.star_hover = 'idle', False
        size = self.star_frames['idle', False].width
        self.star_xy = [self.root.winfo_screenwidth() - size - 28, self.root.winfo_screenheight() - size - 72]
        self.set_star()
        self.star.configure(cursor='hand2')
        self.star.bind('<ButtonPress-1>', lambda e: setattr(self, 'press_at', (e.x_root, e.y_root, False, *self.star_xy)))
        self.star.bind('<B1-Motion>', self.star_drag)
        self.star.bind('<ButtonRelease-1>', self.star_release)
        self.star.bind('<Button-3>', self.menu)
        self.star.bind('<Enter>', lambda e: self.set_star(hover=True))
        self.star.bind('<Leave>', lambda e: self.set_star(hover=False))
        self.press_at = None

    def set_star(self, state=None, hover=None):
        if state is not None:self.star_state = state
        if hover is not None:self.star_hover = hover
        if self.face:
            if state is not None:self.face.send({'t': 'button', 'state': self.star_state})
            return
        self.star_window.show(self.star_frames[self.star_state, self.star_hover], *self.star_xy)

    def star_drag(self, event):
        if self.press_at and max(abs(event.x_root-self.press_at[0]), abs(event.y_root-self.press_at[1])) > 4:
            self.press_at = (*self.press_at[:2], True, *self.press_at[3:])
        if self.press_at and self.press_at[2]:
            self.star_xy = [self.press_at[3] + event.x_root - self.press_at[0], self.press_at[4] + event.y_root - self.press_at[1]]
            self.set_star()

    def star_release(self, event):
        moved = self.press_at and self.press_at[2]
        self.press_at = None
        if not moved:self.toggle_session()

    def menu(self, event):
        menu = tk.Menu(self.root, tearoff=False, bg='#121212', fg=TEXT)
        menu.add_command(label='Stop' if self.session else 'Start', command=self.toggle_session)
        menu.add_command(label='Settings', command=self.settings_window)
        menu.add_separator()
        menu.add_command(label='Quit Starfall', command=self.quit)
        menu.tk_popup(event.x_root, event.y_root)

    def check_open_request(self):
        """Launching Starfall again while it runs counts as a click on the star."""
        try:
            stamp = OPEN_REQUEST.stat().st_mtime_ns
            if stamp > self.open_request_mtime:
                self.open_request_mtime = stamp
                if not self.session:self.start_session()
        except OSError:pass
        if not self.closed:self.root.after(350, self.check_open_request)

    # ---- session -------------------------------------------------------------
    def toggle_session(self):
        if time.monotonic() - self.last_toggle < .4:return  # one click, one toggle
        self.last_toggle = time.monotonic()
        if self.session:self.end_session('star')
        else:self.start_session()

    def start_session(self):
        """One permission the very first time, then it just listens and works."""
        if self.session:return
        self.session = True
        self.ready_until = time.monotonic() + .8   # "Getting ready" while the screen edges light up
        self.hud.set_state('ready')
        self.hud.open(start=self.button_centre()); self.hud.caption('')
        self.set_star('listening')
        if self.settings.get('all_allowed'):
            self.begin_listening()
            return
        def answer(allowed):
            if not self.session:return
            if not allowed:self.end_session('permission declined');return
            self.settings['all_allowed'] = True; self.save()
            self.begin_listening()
        self.hud.ask('Starfall will listen, see your screen and use your mouse and keyboard.',
                     'Asked only once. It works only while the star is lit. Move your mouse to pause it; '
                     'click the star or press Esc twice to stop. Screenshots go to ' + self.recipients() + '.',
                     answer, timeout_s=300, title='Allow Starfall?', voice=False)

    def begin_listening(self):
        if not self.session:return
        self.ready_until = max(getattr(self, 'ready_until', 0), time.monotonic() + .8)
        self.grant_takeover()   # the screen edges light up
        self.start_speech()
        if self.hearing_ready:self.show_listening()
        self.hud.caption('Listening… just talk' if self.hearing_ready else 'Getting ready to hear you…')
        self.slog('session_started', microphone=self.settings.get('input_device_name') or default_input_name(),
                  fast=self.fast_model())

    def button_centre(self):
        """Where the floating star starts when it flies out of the button."""
        if self.face:return 'button'  # the face knows where its button is
        frame = self.star_frames['idle', False]
        return (self.star_xy[0] + frame.width / 2 - self.hud.size / 2, self.star_xy[1] + frame.height / 2 - self.hud.size / 2)

    def show_listening(self):
        """Listening, once the start-up glow has had its moment."""
        wait = getattr(self, 'ready_until', 0) - time.monotonic()
        if wait > 0:self.root.after(int(wait * 1000) + 10, self.show_listening); return
        if self.session and not self.busy and self.hud.state in ('ready', 'idle'):self.hud.set_state('listening')

    def settle(self):
        """Back to Listening when what you said led to nothing to do: chatter, not your voice, a filler."""
        if self.session and not self.busy and not self.pending_intent and not self.utterances \
                and self.hud.state in ('thinking', 'hearing'):
            self.hud.set_state('listening')

    def warm_models(self):
        """You started talking: open the connections the next model calls will use while you speak."""
        now = time.monotonic()
        if now - getattr(self, 'warmed_at', 0) < 20:return
        self.warmed_at = now
        if self.chat_worker:self.chat_send({'type': 'warm', 'provider': self.fast_model()})
        if self.desktop_worker:self.desktop_send({'type': 'warm', 'provider': self.chain()[0]})

    def end_session(self, reason='closed'):
        if not self.session:return
        self.slog('session_ended', reason=reason)
        self.session = False
        self.pending = None; self.queue = []; self.awaiting_reply = None; self.utterances.clear()
        self.pending_intent.clear()
        if self.hud.approval:self.hud.answer_approval(False)
        self.interrupt()
        self.hud.close()
        self.end_takeover()
        self.stop_speech()
        self.close_desktop_worker()
        self.overlay.withdraw()
        self.set_star('idle')
        # Nothing from this session is kept.
        self.messages = []; self.context = []; self.last_request = ''

    def grant_takeover(self):
        self.takeover = True
        self.hud.see_screen = True
        self.glow.show(); self.hud.set_control(True)
        self.sync_desktop_screen()

    def end_takeover(self):
        self.takeover = False
        self.glow.hide(); self.hud.set_control(False)

    # ---- speech: hearing ------------------------------------------------------
    def ensure_hearing(self):
        """The local hearing worker (Silero VAD → Parakeet, desktop/hearing.py): loaded once, kept warm.
        The microphone opens only while a session listens."""
        if self.closed:return None
        if self.hearing and self.hearing.poll() is None:return self.hearing
        if not HEARING_PYTHON.exists():
            self.hud.caption('Hearing is not installed yet: run setup.ps1.'); return None
        try:
            proc = self.hearing = subprocess.Popen([str(HEARING_PYTHON), '-B', str(ROOT/'desktop/hearing.py')], cwd=str(ROOT),
                                                   stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                                   text=True, encoding='utf-8', bufsize=1, creationflags=NO_WINDOW)
        except OSError as exc:
            self.hud.caption(f'Hearing could not start: {exc}'); return None
        def read():
            for line in proc.stdout:
                try:self.events.put(json.loads(line))
                except ValueError:pass
            proc.wait()
            self.events.put({'type': 'hearing_exited', 'pid': proc.pid})
        self.spawn(read)
        return proc

    def start_speech(self):
        if self.closed or not self.session:return
        self.speech = bool(self.ensure_hearing() and self.write(self.hearing, {'type': 'listen', 'device': self.settings.get('input_device_name', '')}))

    def stop_speech(self):
        if self.speech:self.write(self.hearing, {'type': 'pause'})
        self.speech = False

    # ---- speech: understanding -----------------------------------------------
    def on_words(self, text, confidence, grammar):
        if not text:return
        if self.hud.approval and self.confirmation_id:
            action, _ = live_intent(text, confidence, '', True, False)
            if action not in ('approve', 'deny', 'stop'):action = self.approval_reply(text)
            self.slog('approval_reply', text=text, action=action)
            if action in ('approve', 'deny', 'stop'):self.hud.answer_approval(action == 'approve')
            else:self.hud.caption('Say “yes” or “no” (or click Allow / Cancel)')
            return
        action, _ = live_intent(text, confidence)
        if action == 'stop':self.plan = None; self.interrupt(); self.hud.caption('Stopped'); return
        if action == 'live_off':self.end_session('voice: stop listening'); return
        self.utterances.append((text, confidence, grammar))
        self.next_utterance()

    @staticmethod
    def approval_reply(text):
        """While an approval card is open, a short reply answers it, no wake word needed (your voiceprint
        already keeps other voices out): "yes", "allow", "okay, do it" / "no", "cancel", "don't"."""
        words = normalized(text).replace('freefall', '').split()
        if not words or len(words) > 5:return None
        said = ' '.join(words)
        if re.search(r"\b(?:no|nope|nah|cancel|deny|don'?t|do not|stop|wait)\b", said):return 'deny'
        if re.search(r'\b(?:yes|yeah|yep|yup|allow|allowed|approve|okay|ok|sure|confirm|go ahead|do it|go on|fine)\b', said):
            return 'approve'
        return None

    def next_utterance(self):
        """Understand sentences one after another, so the order you said them is the order they act.
        A sentence waiting for the model holds the ones behind it (at most the model's timeout)."""
        while self.utterances and not self.pending_intent and self.session:
            text, confidence, grammar = self.utterances.popleft()
            if chat_command(text) == 'ask_screen' and confidence >= .5:
                self.session_submit('What is on my screen? Answer briefly.', when=self.timing(text)); continue
            self.understand(text, confidence, grammar)
        self.settle()

    @staticmethod
    def timing(text):
        """While busy: "now" for a correction ("no, use Edge"), otherwise "after" (waits for the current task)."""
        return 'now' if CORRECTION.match(strip_wake(text) or text) else 'after'

    def answer_to_question(self, text):
        """A reply to a question a task asked ("Play it?"): True when handled here."""
        pending = self.awaiting_reply
        if not pending or time.monotonic() - pending['at'] > 120:return False
        reply = strip_wake(text).strip(' .!?') or text.strip(' .!?')
        if NO.match(reply):
            self.awaiting_reply = None; self.hud.caption('OK, left it there.'); return True
        if not YES.match(reply) and len(re.findall(r"[\w']+", reply)) > 6:return False  # a new request instead
        self.awaiting_reply = None
        follow = (f'{pending["request"]}. You asked the user: "{pending["question"]}". The user answered: "{reply}". '
                  'Continue from the current screen.')
        self.session_submit(follow, 'act' if pending['mode'] == 'drive' else 'guide'); return True

    def ignored(self, text):
        """Heard, but it sounded like talk rather than a request: say so, and how to make it count."""
        self.slog('ignored_as_chatter', text=text)
        self.hud.caption(f'Ignored as chatter: “{text.strip()}” · start with “Starfall” if it was for me')

    def understand(self, text, confidence, grammar):
        """Is this for Starfall, and does it want an answer, a pointer or an action?"""
        if self.answer_to_question(text):return
        request = strip_wake(text)
        if not request.strip(' .,!?'):  # just "Starfall" / "Hey Starfall"
            self.hud.caption('Yes? I’m listening.'); return
        words = re.findall(r"[\w']+", request)
        if FILLER.fullmatch(request.strip(' .,!?').lower()):return  # "okay", "hmm", "yes": nothing to do, nothing to say
        # Known commands ("open YouTube", "new tab", "close the LinkedIn tab") start at once, with no model call.
        if (grammar == 'neural' or confidence >= .85) and (len(words) >= 2 or request != text.strip()):
            try:
                from quick_commands import quick_plan, tab_request
                instant = quick_plan(request)[0] or tab_request(request) or self.window_command(request)
            except Exception:instant = None
            if instant:
                self.slog('understand', text=text, path='instant')
                self.session_submit(request, 'act', 'fast', when=self.timing(text)); return
        if request != text.strip() and confidence >= .75 and browser_request(request):
            self.session_submit(request, 'act', when=self.timing(text)); return
        wake = normalized(text).startswith('freefall ')
        if re.search(r'[^\x00-\x7f\u2018-\u201d\u2026]', text) and not wake:
            self.ignored(text); return
        local = grammar in ('FreefallCommands', 'FreefallOpen', 'FreefallWake') and confidence >= .85
        # Short commands that start with an action ("scroll down", "go back") stay instant; a bare name
        # ("Notepad", "their channel") goes to the model, which knows the previous request.
        local = local or (len(words) <= 2 and not wake and route(request, True) in ('act', 'guide')) or local_answer(text) or \
            self.settings.get('understanding', 'auto') == 'rules'
        self.slog('understand', text=text, path='local' if local else 'model')
        if local:
            request = addressed(text, confidence)
            if request:self.session_submit(request, when=self.timing(text))
            else:self.ignored(text)
            return
        rid = 'int-' + uuid.uuid4().hex
        context = 'Control of mouse and keyboard is on. ' + (
            f'Starfall is busy with: "{self.last_request}". ' if self.busy and self.last_request else
            f'Previous request: "{self.last_request}".' if self.last_request else '')
        self.pending_intent[rid] = (text, confidence)
        self.hud.caption(text + ' …')
        if not (self.ensure_chat_worker() and self.chat_send({'type': 'intent', 'req': rid, 'text': text,
                                                              'context': context, 'provider': self.fast_model()})):
            self.understood({'req': rid, 'error': 'no worker'}); return
        self.root.after(8000, lambda: rid in self.pending_intent and self.events.put({'type': 'intent', 'req': rid, 'error': 'timeout'}))

    @staticmethod
    def window_command(text):
        """Close / minimize / maximize a window or tab: instant, but "close the door" only if a window has that name."""
        from quick_commands import window_request
        found = window_request(text)
        if not found or not found[1]:return found
        from app_launcher import find_window
        return found if find_window(found[1]) else None

    def understood(self, event):
        pending = self.pending_intent.pop(event.get('req'), None)
        if pending is None or not self.session:return
        text, confidence = pending
        try:self.decide(event, text, confidence)
        finally:self.next_utterance()  # the next sentence you said, now that this one is settled

    def decide(self, event, text, confidence):
        if event.get('error'):  # model unavailable: the local rules decide
            request = addressed(text, confidence)
            if request:self.session_submit(request, when=self.timing(text))
            else:self.ignored(text)
            return
        self.slog('decided', text=text, for_me=event.get('for_me'), route=event.get('route'), depth=event.get('depth'), ms=event.get('ms'))
        if not event.get('for_me'):
            self.ignored(text); return
        kind = {'act': 'act', 'guide': 'guide'}.get(event.get('route'), 'answer')
        request = strip_wake(text) or text
        corrects = event.get('timing') == 'now' and re.search(r'\b(?:instead|actually|rather)\b', request, re.I)
        when = 'now' if corrects else self.timing(text)
        self.session_submit(request, kind, event.get('depth'), when=when, steps=event.get('steps'))

    # ---- tasks ---------------------------------------------------------------
    @property
    def busy(self):return self.run_id is not None

    def session_submit(self, text, kind=None, depth=None, when='now', steps=None):
        text = strip_wake(text.strip()) or text.strip()
        if not text or not self.session:return
        if self.hud.approval:
            self.hud.caption('Choose Allow or Cancel first'); return
        self.hud.caption(text)
        answer = local_answer(text)
        if answer:  # time, date, sums: no model, no screen
            self.hud.card_begin(); self.hud.card_done(answer); return
        if self.busy and when == 'after':  # a further request waits for the current task
            self.queue.append((text, kind, depth, steps))
            self.slog('queued', text=text, behind=self.last_request)
            self.hud.caption('Next: ' + '  ·  '.join(item[0] for item in self.queue)[-90:]); return
        if self.busy:  # a correction replaces the current task (and the rest of its plan)
            self.plan = None
            self.pending = (text, kind, depth, steps); self.interrupt(); return
        kind = kind or route(text, True)
        self.last_request = text
        if not self.takeover:self.grant_takeover()
        if kind == 'act' and steps and len(steps) > 1:
            # Several actions: one step at a time, each checked on screen before the next.
            self.plan = {'goal': text, 'steps': steps, 'index': 0, 'depth': depth}
            self.slog('plan', goal=text, steps=steps)
            self.start_task(steps[0], 'drive', depth)
            return
        self.plan = None
        self.start_task(text, {'act': 'drive', 'guide': 'guide'}.get(kind, 'chat'), depth)

    def start_task(self, text, mode, depth=None):
        # Fast requests go to the API model; deep thinking goes to the Codex subscription.
        self.task_depth = depth if depth in ('fast', 'deep') else request_depth(text)
        chain = self.chain()
        rid = self.run_id = uuid.uuid4().hex
        self.runs[rid] = {'mode': mode, 'text': '', 'request': text}
        self.card_run = None
        self.hud.set_busy(True); self.hud.set_state('thinking'); self.set_star('working')
        self.hud.set_step(f"{self.plan['index'] + 1}/{len(self.plan['steps'])}" if self.plan else None)
        self.slog('task', mode=mode, depth=self.task_depth, model=chain[0], text=text,
                  plan_step=f"{self.plan['index'] + 1}/{len(self.plan['steps'])}" if self.plan else None)
        if self.plan:self.hud.caption(f"Step {self.plan['index'] + 1}/{len(self.plan['steps'])} · {text}")
        if mode == 'chat':
            self.messages = (self.messages + [{'role': 'user', 'content': text}])[-20:]
            payload = {'type': 'chat', 'req': rid, 'mode': 'chat', 'text': text, 'provider': chain[0], 'providers': chain,
                       'messages': self.messages, 'share_screen': True}
            if not (self.ensure_chat_worker() and self.chat_send(payload)):
                self.events.put({'type': 'result', '_run_id': rid, 'status': 'error', 'summary': 'Starfall could not start its chat worker.'})
            return
        payload = {'type': 'run', 'req': rid, 'text': text, 'provider': chain[0], 'providers': chain, 'mode': mode,
                   'target_app': self.target_name(), 'target_hwnd': self.last_target,
                   'session_context': self.context[-4:], 'last_scroll': self.last_scroll, 'action_delay': .22}
        if self.plan:payload.update(goal=self.plan['goal'], steps=self.plan['steps'], step=self.plan['index'] + 1)
        self.context = (self.context + [{'request': text}])[-8:]
        if self.last_target:ctypes.windll.user32.SetForegroundWindow(self.last_target)
        proc = self.ensure_desktop_worker()
        if not (proc and self.desktop_send(payload)):
            self.events.put({'type': 'result', '_run_id': rid, 'status': 'error', 'summary': 'The desktop worker could not start.'})
            self.events.put({'type': 'exited', '_run_id': rid})

    def interrupt(self):
        """Stop the current task only; the session keeps listening."""
        if self.hud.approval and self.confirmation_id:self.hud.answer_approval(False)
        rid = self.run_id
        if not rid:return
        if self.runs.get(rid, {}).get('mode') == 'chat':self.chat_send({'type': 'stop', 'req': rid})
        else:self.desktop_send({'type': 'stop', 'req': rid})

    def finish_task(self, rid):
        """The worker is done with this task: start whatever is waiting."""
        self.runs.pop(rid, None)
        if rid != self.run_id:return
        self.run_id = None
        self.hud.set_busy(False)
        if not self.session:return
        self.set_star('listening')
        self.hud.set_step(None)
        self.hud.set_state('thinking')   # until we know nothing else follows
        if self.pending:
            (text, kind, depth, steps), self.pending = self.pending, None
            self.root.after(60, lambda: self.session_submit(text, kind, depth, steps=steps))
            return
        plan = self.plan
        hiccup = self.last_status == 'error' or (self.last_status == 'stopped' and 'failed' in str(getattr(self, 'last_summary', '')))
        if plan and hiccup and plan['index'] not in plan.setdefault('retried', set()):
            # A hiccup (the model returned nothing, a page was slow): try this step once more.
            plan['retried'].add(plan['index'])
            self.slog('retry_step', number=plan['index'] + 1)
            self.root.after(300, lambda: self.plan is plan and self.start_task(plan['steps'][plan['index']], 'drive', plan['depth']))
            return
        if plan and self.last_status in ('done', 'unverified') and plan['index'] + 1 < len(plan['steps']):
            plan['index'] += 1
            self.root.after(60, lambda: self.plan is plan and self.start_task(plan['steps'][plan['index']], 'drive', plan['depth']))
            return
        if plan and self.last_status not in ('done', 'unverified'):
            # A step failed or asked you something: the rest waits for you instead of running blind.
            self.hud.caption(f"Stopped at step {plan['index'] + 1}/{len(plan['steps'])}: {plan['steps'][plan['index']]}"[:110])
        self.plan = None
        self.hud.set_state('listening')
        if self.queue:
            text, kind, depth, steps = self.queue.pop(0)
            self.root.after(60, lambda: self.session_submit(text, kind, depth, steps=steps))

    def task_event(self, event, kind):
        rid = event.get('_run_id')
        record = self.runs.get(rid)
        if record is None or rid != self.run_id:return
        hud = self.hud
        if kind == 'status':hud.caption(event.get('text', 'Working') + '…')
        elif kind == 'command':
            line = event.get('line', '')
            parts = line.split()
            if parts and parts[0] == 'scroll' and len(parts) >= 5:
                try:self.last_scroll = [time.monotonic(), int(parts[3]), int(parts[4])]
                except ValueError:pass
            self.slog('command', line=line[:200])
            if not line.startswith(('done', 'say', 'answer')):hud.set_state('acting')
        elif kind == 'target':
            x, y = self.target_position(event)
            duration = max(.12, event.get('lead', 0))
            hud.fly_to(x, y, duration)
        elif kind == 'drawing' and event.get('verb') != 'answer':self.draw(event)
        elif kind == 'confirm':self.ask_approval(event)
        elif kind == 'confirm_closed':
            if self.confirmation_id == event.get('id') and hud.approval:hud.dismiss_card(); self.confirmation_id = None
        elif kind in ('chat_partial', 'chat_delta', 'say'):
            if kind == 'chat_partial':record['text'] = event.get('text', '')
            else:record['text'] += ('\n\n' if record['text'] else '') + event.get('text', '')
            if record['mode'] == 'chat' and record['text'].lstrip().startswith('ACT'):return  # becomes a task, not an answer
            if self.card_run != rid:self.card_run = rid; hud.card_begin()
            hud.card_stream(record['text'] or '…')
        elif kind == 'result':
            state = event.get('status', 'error')
            summary = str(event.get('summary') or event.get('error') or state)
            self.slog('result', mode=record['mode'], status=state, text=summary[:200])
            self.last_status = state
            self.last_summary = summary
            handed = re.match(r'\s*ACT:\s*(.+)', record['text'] or summary, re.S) if record['mode'] == 'chat' else None
            if handed:  # the answering model says this is something to do: do it, no modes
                instruction = ' '.join(handed[1].split())[:300]
                self.slog('handed_over', text=instruction)
                if self.card_run == rid:hud.dismiss_card()
                self.pending = (instruction, 'act', None, None)
                self.finish_task(rid)
                return
            if record['mode'] == 'chat':
                text = record['text'] or 'Stopped.' if state == 'stopped' else summary
                if state == 'done':self.messages.append({'role': 'assistant', 'content': text})
            else:
                text = record['text'] if record['text'] and summary in record['text'] else \
                    (record['text'] + '\n\n' if record['text'] else '') + summary
                if self.context:self.context[-1]['result'] = summary
                if state == 'asked':  # the task asks you something ("Play it?"); your reply continues it
                    self.awaiting_reply = {'question': summary, 'request': record['request'], 'mode': record['mode'], 'at': time.monotonic()}
            if self.card_run != rid:hud.card_begin()
            hud.card_done(text, 'answer' if state in ('done', 'unverified', 'asked') else 'error')
            if state == 'asked':hud.caption('Waiting for your answer: ' + summary[:80])
            if record['mode'] == 'chat':self.finish_task(rid)
            else:hud.set_busy(False)
        elif kind == 'exited':self.finish_task(rid)

    def ask_approval(self, event):
        """Sending, deleting, buying and posting ask first, in the card."""
        self.confirmation_id = event['id']
        self.slog('approval_asked', summary=event.get('summary'), reason=event.get('reason'))
        rid = self.run_id
        def answer(value):
            if self.confirmation_id != event['id']:return
            self.confirmation_id = None
            self.desktop_send({'type': 'confirm', 'id': event['id'], 'approved': value, 'surface': 'hud', 'req': rid})
            self.hud.set_state('acting' if value else 'listening')
        self.hud.ask(event['summary'], event.get('reason', ''), answer, event.get('timeout_s', 55))

    def target_position(self, event):
        display = event.get('display') or {}
        x = display.get('width_pt', self.root.winfo_screenwidth()) / max(1, event['width'])
        y = display.get('height_pt', self.root.winfo_screenheight()) / max(1, event['height'])
        return display.get('x', 0) + event['x'] * x, display.get('y', 0) + event['y'] * y

    def draw(self, event):
        if not hasattr(self, 'renderer'):
            from overlay import Renderer
            self.renderer = Renderer(self.overlay_canvas, self.overlay)
        self.renderer.draw(event, self.root.winfo_screenwidth(), self.root.winfo_screenheight())
        style(self.overlay, click_through=True)

    # ---- models ----------------------------------------------------------------
    def fast_model(self):
        """The quick model: the chosen API model if it has a key, else any API model with a key."""
        env = models.worker_env()
        for spec in [self.settings.get('fast_model', '')] + [spec for _, spec, _, kind in models.CATALOG if kind == 'api']:
            if spec and models.vendor(spec) in API_VENDORS and models.usable(spec, env):return spec
        return self.settings.get('deep_model') or 'chatgpt:default'

    def chain(self, depth=None):
        """Fast requests try the API model first, deep ones the Codex subscription; each falls back to the other."""
        fast, deep = self.fast_model(), self.settings.get('deep_model') or 'chatgpt:default'
        first, second = (deep, fast) if (depth or self.task_depth) == 'deep' else (fast, deep)
        return list(dict.fromkeys([first, second]))

    def recipients(self):
        names = {'chatgpt': 'OpenAI', 'codex': 'OpenAI', 'openai': 'OpenAI', 'anthropic': 'Anthropic',
                 'gemini': 'Google', 'openrouter': 'OpenRouter'}
        out = [names.get(models.vendor(s), models.vendor(s)) for s in self.chain('fast') if models.vendor(s) not in models.LOCAL]
        return ', '.join(dict.fromkeys(out)) or 'a model on this PC'

    # ---- workers ---------------------------------------------------------------
    def spawn(self, target):
        thread = threading.Thread(target=target, daemon=True)
        self.threads = [t for t in self.threads if t.is_alive()] + [thread]
        thread.start()

    def worker(self, flag, on_exit):
        proc = subprocess.Popen([str(PYTHON), '-I', '-B', str(ROOT/'desktop/worker.py'), flag], cwd=str(ROOT),
                                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
                                encoding='utf-8', creationflags=NO_WINDOW, bufsize=1, env=models.worker_env())
        def read():
            for line in proc.stdout:
                try:item = json.loads(line)
                except ValueError:continue
                req = str(item.get('req') or '')
                if req and not req.startswith(('test-', 'stt-', 'int-')):item['_run_id'] = req
                self.events.put(item)
            proc.wait()
            self.events.put({'type': on_exit, 'pid': proc.pid})
        self.spawn(read)
        return proc

    @staticmethod
    def write(proc, message):
        try:
            if proc and proc.poll() is None:
                proc.stdin.write(json.dumps(message) + '\n'); proc.stdin.flush(); return True
        except (OSError, ValueError):pass
        return False

    def ensure_chat_worker(self):
        """One long-lived worker keeps the models warm between requests."""
        if self.closed:return None
        if self.chat_worker and self.chat_worker.poll() is None:return self.chat_worker
        try:self.chat_worker = self.worker('--chat-server', 'chat_worker_exited')
        except OSError:return None
        for spec in dict.fromkeys(self.chain('fast') + self.chain('deep')):self.chat_send({'type': 'warm', 'provider': spec})
        return self.chat_worker

    def chat_send(self, message):return self.write(self.chat_worker, message)

    def ensure_desktop_worker(self):
        if self.closed:return None
        if self.desktop_worker and self.desktop_worker.poll() is None:return self.desktop_worker
        try:self.desktop_worker = self.worker('--desktop-server', 'desktop_worker_exited')
        except OSError:return None
        self.desktop_share = self.takeover
        self.desktop_send({'type': 'start', 'screen': self.desktop_share, 'provider': self.settings.get('deep_model', 'chatgpt:default')})
        return self.desktop_worker

    def desktop_send(self, message):return self.write(self.desktop_worker, message)

    def sync_desktop_screen(self):
        if not self.session:return
        self.ensure_desktop_worker()
        if self.takeover != self.desktop_share:
            self.desktop_share = self.takeover
            self.desktop_send({'type': 'screen', 'enabled': self.takeover})

    def close_desktop_worker(self):
        proc, self.desktop_worker = self.desktop_worker, None
        self.desktop_share = None
        if proc:
            self.write(proc, {'type': 'shutdown'})
            try:proc.stdin.close()
            except OSError:pass
        return proc

    # ---- events ----------------------------------------------------------------
    def poll(self):
        try:
            while True:
                event = self.events.get_nowait()
                try:self.handle(event)
                except Exception:self.log_error(*sys.exc_info())
        except queue.Empty:pass
        if not self.closed:self.root.after(30, self.poll)

    def handle(self, event):
        kind = event.get('type')
        if kind == 'toggle':self.toggle_session(); return
        if kind == 'emergency_stop':self.end_session('Esc twice'); return
        if kind == 'face_answer':self.hud.face_answer(event.get('id'), event.get('value')); return
        if kind == 'face_menu':
            item = event.get('item')
            if item == 'settings':self.settings_window()
            elif item == 'quit':self.quit()
            elif item == 'toggle':self.toggle_session()
            return
        if kind == 'face_exited':self.quit(); return
        if kind == 'face_ready':return
        if str(event.get('req', '')).startswith('test-'):
            if kind == 'result':self.finish_model_test(event)
            return
        if kind == 'intent':self.understood(event)
        elif kind == 'transcript':
            self.slog('heard', text=event.get('text'), raw=event.get('raw'), seconds=event.get('seconds'), ms=event.get('ms'),
                      after=event.get('after'), voice=event.get('voice'), snr_db=event.get('snr_db'), noise_db=event.get('noise_db'),
                      busy=self.busy)
            if self.session and self.speech:self.on_words(event.get('text', ''), event.get('confidence', .95), 'neural')
        elif kind == 'speaking':
            if not self.session:pass
            elif event.get('on'):  # you started talking
                self.warm_models()
                if not self.hud.approval:
                    if self.hud.state != 'hearing':self.state_before_hearing = self.hud.state
                    self.hud.set_state('hearing')
                if not self.busy:self.hud.caption('…')
            elif self.hud.state == 'hearing':  # you stopped: the words are on their way
                if self.busy:self.hud.set_state(getattr(self, 'state_before_hearing', 'working'))
                else:self.hud.set_state('thinking'); self.root.after(4000, self.settle)
        elif kind == 'listening':
            self.slog('listening', device=event.get('device'), switched=event.get('switched'))
            if event.get('switched') and self.session:self.hud.caption(f"Listening on {event.get('device')}")
            if not self.busy and self.session:
                self.show_listening()
                if self.hud.caption_text.startswith('Getting ready'):self.hud.caption('Listening… just talk')
        elif kind == 'audio_level':self.hud.set_level(event.get('level', 0))
        elif kind == 'ready':
            self.hearing_ready = True
            if self.session:
                self.show_listening()
                if self.hud.caption_text.startswith('Getting ready'):self.hud.caption('Listening… just talk')
            self.slog('hearing_ready', ms=event.get('ms'), voiceprint=event.get('voiceprint'))
        elif kind == 'ignored':
            self.slog('ignored', why=event.get('why'), score=event.get('score'), seconds=event.get('seconds'))
            self.settle()
        elif kind == 'error':
            self.slog('hearing_error', message=event.get('message'))
            if self.session:self.hud.caption(str(event.get('message', 'Hearing problem'))[:90])
        elif kind == 'hearing_exited':
            if self.hearing and self.hearing.pid == event.get('pid'):self.hearing = None; self.hearing_ready = False
            if self.session and self.speech:self.speech = False; self.root.after(1000, self.start_speech)  # restart and keep listening
        elif kind == 'chat_worker_exited':
            if self.chat_worker and self.chat_worker.pid == event.get('pid'):self.chat_worker = None
            record = self.runs.get(self.run_id)
            if record and record['mode'] == 'chat':
                self.events.put({'type': 'result', '_run_id': self.run_id, 'status': 'error', 'summary': 'The chat worker stopped. Say it again.'})
        elif kind == 'desktop_worker_exited':
            if self.desktop_worker and self.desktop_worker.pid == event.get('pid'):self.desktop_worker = None; self.desktop_share = None
            record = self.runs.get(self.run_id)
            if record and record['mode'] != 'chat':
                rid = self.run_id
                self.events.put({'type': 'result', '_run_id': rid, 'status': 'error', 'summary': 'The desktop worker stopped.'})
                self.events.put({'type': 'exited', '_run_id': rid})
        elif kind == 'log' and event.get('_run_id') == self.run_id:
            message = str(event.get('message', ''))
            self.slog('worker', message=message[:300])
            if message.startswith('turn ') and not self.hud.approval and self.hud.state != 'hearing':
                self.hud.set_state('thinking')   # the model is looking at the new screen
        elif kind in ('status', 'command', 'target', 'drawing', 'confirm', 'confirm_closed', 'chat_partial',
                      'chat_delta', 'say', 'result', 'exited'):
            self.task_event(event, kind)

    # ---- Windows ---------------------------------------------------------------
    def hotkeys(self):
        """Ctrl+Space, Ctrl+Shift+L, Ctrl+Alt+S and Ctrl+Alt+Shift+Space all do what the star does; Esc twice stops."""
        u = ctypes.windll.user32
        if not u.RegisterHotKey(None, 1, 0x4002, 0x20):u.RegisterHotKey(None, 1, 0x4006, 0x20)
        for ident, mods, key in ((2, 0x4006, 0x4c), (3, 0x4003, 0x53), (4, 0x4007, 0x20)):u.RegisterHotKey(None, ident, mods, key)
        msg = wintypes.MSG()
        escape_down, last_escape = False, 0
        try:
            while not self.closed:
                if u.PeekMessageW(ctypes.byref(msg), None, 0x312, 0x312, 1):self.events.put({'type': 'toggle'})
                down = bool(u.GetAsyncKeyState(0x1b) & 0x8000)
                if down and not escape_down:
                    now = time.monotonic()
                    if now - last_escape < 1:self.events.put({'type': 'emergency_stop'})
                    last_escape = now
                escape_down = down
                time.sleep(.03)
        finally:
            for ident in (1, 2, 3, 4):u.UnregisterHotKey(None, ident)

    def track_focus(self):
        """Remember the app you were using: tasks act there."""
        u = ctypes.windll.user32
        u.GetForegroundWindow.restype = wintypes.HWND
        hwnd = u.GetForegroundWindow()
        pid = wintypes.DWORD()
        u.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value and pid.value != os.getpid():self.last_target = hwnd
        if not self.closed:self.root.after(180, self.track_focus)

    def target_name(self):
        if not self.last_target:return ''
        pid = wintypes.DWORD()
        ctypes.windll.user32.GetWindowThreadProcessId(self.last_target, ctypes.byref(pid))
        k = ctypes.windll.kernel32
        k.OpenProcess.restype = wintypes.HANDLE
        k.CloseHandle.argtypes = [wintypes.HANDLE]
        handle = k.OpenProcess(0x1000, False, pid.value)
        if not handle:return ''
        try:
            buf = ctypes.create_unicode_buffer(2048); length = wintypes.DWORD(2048)
            if k.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(length)):return Path(buf.value).stem
        finally:k.CloseHandle(handle)
        return ''

    # ---- settings ----------------------------------------------------------------
    def settings_window(self):
        """Models, API keys and microphone. Everything else just works."""
        if getattr(self, 'settings_win', None) is not None and self.settings_win.winfo_exists():
            self.settings_win.lift(); return
        win = self.settings_win = tk.Toplevel(self.root)
        win.title('Starfall settings'); win.configure(bg=BG); win.resizable(False, False)
        win.bind('<Escape>', lambda e: win.destroy())
        def label(text, size=10, color=MUTED, bold=False, pady=(0, 4)):
            tk.Label(win, text=text, bg=BG, fg=color, font=('Segoe UI', size, 'bold' if bold else 'normal'),
                     anchor='w', justify='left', wraplength=520).pack(fill='x', padx=24, pady=pady)
        label('Settings', 18, TEXT, True, (20, 12))
        api = [spec for _, spec, _, kind in models.CATALOG if kind == 'api']
        label('Fast model: opening, clicking, typing, short answers (an API model)')
        fast = ttk.Combobox(win, values=api); fast.set(self.settings.get('fast_model', '')); fast.pack(fill='x', padx=24, pady=(0, 10))
        label('Deep model: research, comparing, writing, planning')
        deep = ttk.Combobox(win, values=['chatgpt:default'] + api); deep.set(self.settings.get('deep_model', 'chatgpt:default'))
        deep.pack(fill='x', padx=24, pady=(0, 14))
        label('API keys: kept encrypted in Windows Credential Manager, never in files', pady=(0, 6))
        keys = tk.Frame(win, bg=BG); keys.pack(fill='x', padx=24)
        for row, (name, title) in enumerate((('OPENAI_API_KEY', 'OpenAI'), ('ANTHROPIC_API_KEY', 'Anthropic'),
                                             ('GEMINI_API_KEY', 'Google Gemini'), ('OPENROUTER_API_KEY', 'OpenRouter'))):
            tk.Label(keys, text=title, bg=BG, fg=TEXT, width=14, anchor='w').grid(row=row, column=0, sticky='w', pady=3)
            badge = tk.Label(keys, bg=BG, width=14, anchor='w', font=('Segoe UI', 9))
            badge.grid(row=row, column=1, sticky='w')
            entry = tk.Entry(keys, show='•', bg=PANEL, fg=TEXT, insertbackground=ACCENT, relief='flat', width=26)
            entry.grid(row=row, column=2, padx=6, ipady=3)
            def refresh(name=name, badge=badge):
                saved = models.has_key(name)
                badge.configure(text=('Saved ' + models.key_hint(name)) if saved else 'Not set', fg='#7fd1a8' if saved else DIM)
            def store(name=name, entry=entry, refresh=refresh):
                try:models.save_key(name, entry.get())
                except (ValueError, OSError) as exc:messagebox.showerror('API key', str(exc), parent=win); return
                entry.delete(0, 'end'); refresh()
            def remove(name=name, refresh=refresh):models.delete_key(name); refresh()
            refresh()
            for col, (text, cmd) in enumerate((('Save', store), ('Remove', remove)), 3):
                tk.Button(keys, text=text, command=cmd, bg=PANEL, fg=TEXT, relief='flat', padx=8).grid(row=row, column=col, padx=2)
        label('Microphone', pady=(16, 4))
        default = f'Follow Windows (now: {default_input_name() or "default"})'
        mic = ttk.Combobox(win, values=[default] + [d['name'] for d in recording_devices()], state='readonly')
        mic.set(self.settings.get('input_device_name') or default); mic.pack(fill='x', padx=24)
        self.test_label = tk.Label(win, text='', bg=BG, fg=TEXT, font=('Consolas', 9), anchor='w', justify='left')
        self.test_label.pack(fill='x', padx=24, pady=(14, 0))
        def apply():
            self.settings.update(fast_model=fast.get().strip(), deep_model=deep.get().strip() or 'chatgpt:default',
                                 input_device_name='' if mic.get() == default else mic.get())
            self.save()
            for spec in dict.fromkeys(self.chain('fast') + self.chain('deep')):self.chat_send({'type': 'warm', 'provider': spec})
        buttons = tk.Frame(win, bg=BG); buttons.pack(fill='x', padx=24, pady=18)
        tk.Button(buttons, text='Save', command=lambda: (apply(), win.destroy()), bg=ACCENT, fg=BG, relief='flat',
                  padx=18, pady=6, font=('Segoe UI', 10, 'bold')).pack(side='right')
        tk.Button(buttons, text='Save and test models', command=lambda: (apply(), self.test_models()), bg=PANEL, fg=TEXT,
                  relief='flat', padx=12, pady=6).pack(side='right', padx=8)

    def test_models(self):
        """Ask the fast and the deep model for a one-word reply, one at a time."""
        self.model_tests = list(dict.fromkeys([self.fast_model(), self.settings.get('deep_model', 'chatgpt:default')]))
        self.model_results = []
        if self.ensure_chat_worker():self.next_model_test()

    def next_model_test(self):
        if self.model_tests:
            spec = self.model_tests.pop(0); self.model_test_started = time.monotonic()
            self.model_results.append([spec, 'testing…'])
            self.chat_send({'type': 'chat', 'req': 'test-' + uuid.uuid4().hex, 'providers': [spec], 'text': 'Reply with exactly: OK',
                            'messages': [{'role': 'user', 'content': 'Reply with exactly: OK'}]})
        label = getattr(self, 'test_label', None)
        if label is not None and label.winfo_exists():
            label.configure(text='\n'.join(f'{models.describe(spec):34} {result}' for spec, result in self.model_results))

    def finish_model_test(self, event):
        if not getattr(self, 'model_results', None):return
        ok = event.get('status') == 'done'
        self.model_results[-1][1] = (f'✓ answered in {time.monotonic()-self.model_test_started:.1f}s' if ok else
                                     '✗ ' + ' '.join(str(event.get('summary', 'failed')).split())[:120])
        self.next_model_test()

    # ---- quit ------------------------------------------------------------------
    def quit(self):
        if self.closed:return
        self.end_session('quit')
        self.closed = True
        self.glow.close()
        if self.face:self.face.send({'t': 'quit'})
        workers = [p for p in (self.chat_worker, self.hearing, self.close_desktop_worker()) if p]
        for proc in (self.chat_worker, self.hearing):
            if proc:
                try:proc.stdin.close()  # EOF: the worker stops and exits
                except OSError:pass
        for timer in self.root.tk.call('after', 'info'):self.root.after_cancel(timer)
        try:self.root.destroy()
        except tk.TclError:pass  # a callback's command still registered: the process ends anyway
        for proc in workers:
            try:proc.wait(timeout=4)
            except subprocess.TimeoutExpired:proc.terminate()
        for thread in self.threads:
            if thread is not threading.current_thread():thread.join(timeout=1)


def main():
    try:ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:pass
    kernel = ctypes.windll.kernel32
    kernel.CreateMutexW.restype = wintypes.HANDLE
    mutex = kernel.CreateMutexW(None, False, 'Local\\StarfallPersonalAssistant')  # noqa: F841 (held while running)
    if kernel.GetLastError() == 183:  # already running: that counts as a click on its star
        OPEN_REQUEST.write_text(str(time.time()))
        return
    face = None
    if '--face' in sys.argv:  # started by starfall-face.exe, which draws; we think
        from face_link import FaceLink
        face = FaceLink(queue.Queue()).start()
    try:
        Starfall(face=face).root.mainloop()
    except Exception:
        import traceback
        (STATE / 'starfall-error.log').write_text(traceback.format_exc(), encoding='utf-8')
        raise


if __name__ == '__main__':
    main()
