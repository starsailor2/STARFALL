"""Starfall: click the star, talk, watch it work.

The only things on screen are the star, a one-line status bar and answer cards (hud.py),
the control glow and cursor (glow.py), and drawings when it points something out (overlay.py).
Two background workers do the work: a chat worker (transcription, understanding, answers)
and a desktop worker (seeing the screen and acting). Routines are saved by explicit choice.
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
from hud import Hud, exclude_from_capture
from live_voice import chat_command, live_intent, normalized
from routines import Routines, checked, chrome_tabs, launch_tab, memory_command, spoken_trigger
from planner import MAX_REPLANS, REPLAN_ON, add_finding, compose_request, max_steps, notebook, replan_request
from progress import checklist
from motion import MOTION
import providers as models
from session_router import addressed, browser_request, depth as request_depth, local_answer, route, strip_wake

ROOT = Path(__file__).resolve().parents[1]
STATE = ROOT / 'state'
STATE.mkdir(exist_ok=True)
HEARING_PYTHON = ROOT / '.venv/Scripts/python.exe'  # setup.ps1 creates it
HEARING_KEEP_S = 300  # the speech model stays loaded this long after a session, then its memory is freed
OPEN_REQUEST = STATE / 'starfall-open.request'
PYTHON = ROOT / 'runtime/PFiles64/Freefall/brain/python/python.exe'
NO_WINDOW = subprocess.CREATE_NO_WINDOW
BG, PANEL, BORDER, TEXT, MUTED, DIM, ACCENT = '#191919', '#242424', '#373737', '#eeece8', '#a6a29b', '#77746e', '#f4b47e'

DEFAULTS = {'fast_model': 'openai:gpt-6-luna', 'deep_model': 'chatgpt:default', 'input_device_name': '',
            'all_allowed': False}
API_VENDORS = ('openai', 'anthropic', 'gemini', 'openrouter')
LOCAL_VENDORS = tuple(models.LOCAL_SERVERS)  # Ollama, LM Studio: models on this PC, chosen in Settings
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
        self.routines = Routines(self.settings_path.with_name('routines.json'))
        self.teachable = None
        self.memory_panel = None
        self.events = face.events if face else queue.Queue()  # the face's messages arrive in the same queue
        self.closed = False
        self.session = False
        self.takeover = False
        self.speech = False
        self.listen_id = None
        self.tab_job = None
        self.last_shortcut = ('', 0.0)
        self.hearing = self.chat_worker = self.desktop_worker = None
        self.desktop_share = None
        self.runs = {}            # run id -> {'mode', 'text', 'request'}
        self.run_id = None        # the task in progress, until its worker has finished it
        self.task_depth = 'fast'
        self.pending = None       # (text, kind, depth) waiting for the current task to stop
        self.next_timer = None
        self.queue = []           # further requests said while a task runs ("then save it")
        self.plan = None          # a multi-step request being done step by step: goal, steps, index, findings
        self.replanning = None    # the id of the replan request the plan waits for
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
        self.work_at = None       # where this request last aimed (screen pixels): its answer card goes there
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
            if self.settings.get('idle_listening'):self.set_star('idle')
        else:
            self.build_star()
            self.hud = Hud(self.root, {'submit': self.session_submit})
            self.glow = ControlGlow(self.root)
        # Drawings, answers anywhere on screen and the pointer's trail are the hud's: the native face draws them,
        # the Tk fallback makes its drawing overlay only when something is first drawn.
        # Starfall's own windows never appear in the screenshots it sends.
        exclude_from_capture(self.root)
        try:self.open_request_mtime = OPEN_REQUEST.stat().st_mtime_ns  # an old request is not a click
        except OSError:self.open_request_mtime = 0
        if not self.face:  # the face has the hotkeys and Esc twice
            hotkeys = threading.Thread(target=self.hotkeys, daemon=True)
            self.threads.append(hotkeys); hotkeys.start()
        self.root.after(60, self.poll)
        self.root.after(180, self.track_focus)
        self.root.after(350, self.check_open_request)
        self.root.after(900, lambda: self.ensure_chat_worker())
        # The speech model (~840 MB) loads when it is needed: the first click, or now for idle listening.
        if self.settings.get('idle_listening') or self.settings.get('keep_hearing_loaded'):
            self.root.after(1500, lambda: self.ensure_hearing())

    def log_error(self, kind, value, trace):
        import traceback
        with open(STATE / 'starfall-error.log', 'a', encoding='utf-8') as log:
            log.write(time.strftime('%Y-%m-%d %H:%M:%S ') + ''.join(traceback.format_exception(kind, value, trace)))

    def save(self):
        tmp = self.settings_path.with_suffix('.tmp')
        tmp.write_text(json.dumps(self.settings, indent=2), encoding='utf-8')
        tmp.replace(self.settings_path)

    def slog(self, step, **data):
        """Optional local diagnostics, off by default. See hearing/live_report.py."""
        if not self.settings.get('session_log', False) and os.environ.get('STARFALL_SESSION_LOG') != '1':return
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
                            for state in ('idle', 'standby', 'listening', 'working') for hover in (False, True)}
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
            if state is not None:self.face.send({'t': 'button', 'state': self.star_state,
                                                 'standby': self.settings.get('idle_listening') is True})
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
        menu.add_command(label='Pause idle listening' if self.settings.get('idle_listening') else 'Enable idle listening',
                         command=self.toggle_standby)
        menu.add_command(label='Memory', command=self.open_memory)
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
        if self.tab_job and not self.session:self.finish_tabs()
        elif self.session:self.end_session('star')
        else:self.start_session()

    def start_session(self):
        """One permission the very first time, then it just listens and works."""
        if self.session or self.tab_job:return
        if self.memory_panel and self.memory_panel.winfo_exists():
            self.memory_panel.lift()
            return
        self.stop_speech()
        self.cancel_release()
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
        if self.chat_worker:self.warm_deep()   # (a chat worker started later warms it itself)
        if self.hearing_ready:self.show_listening()
        self.hud.caption('Listening… just talk' if self.hearing_ready else 'Getting ready to hear you…')
        self.slog('session_started', microphone=self.settings.get('input_device_name') or default_input_name(),
                  fast=self.fast_model())
        self.check_routines()

    def check_routines(self):
        """A weekly, non-blocking nudge, only while listening and between requests."""
        if not self.session:return
        self.review_timer = self.root.after(3600000, self.check_routines)
        if self.busy or self.hud.approval or self.pending_intent or self.hud.state == 'hearing':return
        try:note = self.routines.reminder()
        except OSError:return
        if note:self.hud.card_done(note)

    def open_memory(self):
        if self.memory_panel and self.memory_panel.winfo_exists():
            self.memory_panel.lift(); return
        if self.busy or self.hud.approval:
            self.hud.caption('Finish the current task before opening Memory.'); return
        from memory_panel import MemoryPanel
        self.end_session('opened memory')
        self.stop_speech()
        self.set_star('idle')
        self.memory_panel = MemoryPanel(self.root, self.routines)
        self.memory_panel.bind('<Destroy>', lambda e: self.root.after_idle(self.arm_standby)
                               if e.widget is self.memory_panel and not self.closed else None)

    def routine_request(self, text, confidence):
        key = spoken_trigger(text, self.routines.shortcuts())
        if key:
            if confidence >= .75:self.run_tabs(key)
            return True
        if text.strip(' .,!?').casefold() in self.routines.shortcuts():
            if not self.busy:self.hud.caption('Say “Starfall” before the shortcut name.')
            return True
        command = memory_command(strip_wake(text))
        if not command:return False
        verb, name = command
        hud = self.hud
        if hud.approval:return True
        if confidence < .75 or not normalized(text).startswith('freefall '):
            hud.card_done('Start with “Starfall” to use Memory.'); return True
        if self.busy or self.plan or self.pending:
            hud.card_done('Wait for this task to finish first.'); return True
        self.awaiting_reply = None
        if verb == 'review':
            self.open_memory(); return True
        if self.routines.error:
            hud.card_done(self.routines.error, 'error'); return True
        key = name.casefold()
        if verb == 'run':
            row = self.routines.items.get(key)
            if not row:
                hud.card_done(f'No routine named “{name}”. Say “Starfall, review memory”.'); return True
            steps = row['steps'].copy()
            if chrome_tabs(steps):
                self.run_tabs(key); return True
            self.session_submit(' then '.join(steps), 'act', steps=steps, routine=key)
            return True
        if not self.teachable:
            hud.card_done('Complete a task first, or add your own steps in Memory.'); return True
        try:
            name, steps = checked(name, self.teachable)
            if key in self.routines.items:raise ValueError('That name is taken. Edit it in Memory.')
            preview = '\n'.join(f'{i}. {s}' for i, s in enumerate(steps, 1))
            if len(preview) > 240:raise ValueError('Too long for a quick preview. Add the steps in Memory.')
        except ValueError as exc:
            hud.card_done(str(exc), 'error'); return True
        def save(allowed):
            if not self.session:return
            if not allowed:hud.card_done('Nothing saved.'); return
            try:self.routines.save(name, steps)
            except (OSError, ValueError) as exc:
                hud.card_done(f'Could not save. {exc}', 'error'); return
            hud.card_done(f'Saved on this PC. Say “Starfall, run routine {name}”.')
        hud.ask(preview, 'Save these steps on this PC? Check for private details first.', save,
                title=f'Remember “{name}”?', voice=False)
        return True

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

    def warm_deep(self):
        """A session started: the chat worker starts the deep model (Codex app-server) while you talk, so a deep
        answer or a fallback does not wait for it. Idle Starfall does not keep one running."""
        fast = self.fast_model()
        for spec in self.chain('deep'):
            if spec != fast:self.chat_send({'type': 'warm', 'provider': spec})

    def cool_deep(self):
        """No session: stop the chat worker's Codex app-servers, unless Codex is also the fast model."""
        if self.chat_worker and models.vendor(self.fast_model()) not in ('chatgpt', 'codex'):
            self.chat_send({'type': 'cool'})

    def end_session(self, reason='closed'):
        if self.tab_job:self.finish_tabs()
        if not self.session:return
        self.slog('session_ended', reason=reason)
        self.session = False
        self.cancel_next()
        if getattr(self, 'review_timer', None):self.root.after_cancel(self.review_timer)
        self.teachable = self.plan = self.replanning = None
        self.pending = None; self.queue = []; self.awaiting_reply = None; self.utterances.clear()
        self.pending_intent.clear()
        if self.hud.approval:self.hud.answer_approval(False)
        self.interrupt()
        self.cool_deep()   # after the stop: the worker lets a stopping reply finish first
        self.hud.close()
        self.end_takeover()
        self.stop_speech()
        self.close_desktop_worker()
        self.set_star('idle')
        # Drop temporary context. Explicitly saved routines are separate.
        self.messages = []; self.context = []; self.last_request = ''; self.work_at = None
        if reason not in ('quit', 'opened memory', 'Esc twice', 'voice: stop listening'):self.arm_standby()
        self.schedule_release()

    def schedule_release(self):
        """Free the speech model (~840 MB) after HEARING_KEEP_S idle; the next click loads it again."""
        self.cancel_release()
        if not self.closed:self.release_timer = self.root.after(HEARING_KEEP_S * 1000, self.release_hearing)

    def cancel_release(self):
        if getattr(self, 'release_timer', None):self.root.after_cancel(self.release_timer)
        self.release_timer = None

    def release_hearing(self):
        self.release_timer = None
        busy = self.session or self.speech or self.tab_job
        if busy or self.settings.get('idle_listening') or self.settings.get('keep_hearing_loaded'):return
        proc, self.hearing, self.hearing_ready = self.hearing, None, False
        if proc and proc.poll() is None:
            try:proc.stdin.close()   # EOF: the worker closes the microphone and exits
            except OSError:pass
            self.slog('hearing_released')

    def toggle_standby(self):
        self.settings['idle_listening'] = not self.settings.get('idle_listening', False)
        if not self.session and not self.settings['idle_listening']:
            self.finish_tabs()
            self.stop_speech()
        self.set_star(self.star_state if self.session else 'idle')
        self.save()
        if self.settings['idle_listening']:
            self.cancel_release()
            if self.hearing_ready:self.arm_standby()
            else:self.ensure_hearing()   # arm_standby runs when it says ready
        elif not self.session:self.schedule_release()

    def arm_standby(self):
        """No desktop worker, screen sharing or voice intent model while idle."""
        if self.closed or self.session or self.speech or not self.hearing_ready:return
        if self.memory_panel and self.memory_panel.winfo_exists():return
        if self.settings.get('idle_listening') is not True:return
        self.set_star('idle')
        names = self.routines.shortcuts()
        if names:self.start_speech(idle_names=names)

    def run_tabs(self, key):
        """Run a saved, fixed list of websites from the local voice trigger."""
        if self.busy or self.plan or self.pending or self.next_timer or self.hud.approval:return
        if not self.session and key not in self.routines.shortcuts():return
        now = time.monotonic()
        if self.last_shortcut[0] == key and now - self.last_shortcut[1] < 10:return
        row = self.routines.items[key]
        tabs = chrome_tabs(row['steps'])
        if not tabs:return
        self.last_shortcut = (key, now)
        self.awaiting_reply = self.teachable = None
        job = self.tab_job = dict(steps=row['steps'], index=0)
        if not self.session:
            self.hud.open(start=self.button_centre())
            self.glow.show()
        self.hud.set_busy(True)
        self.hud.set_state('working')

        def done(text, kind='answer'):
            self.hud.set_busy(False)
            self.hud.card_done(text, kind)
            if self.session:self.finish_tabs()
            else:self.root.after(2400, lambda: self.tab_job is job and self.finish_tabs())

        def advance():
            if self.tab_job is not job:return
            i = job['index']
            if i == len(tabs):
                try:self.routines.update(key, 'used')
                except OSError:
                    done('Tabs opened. Could not save the usage count.', 'error'); return
                done(f'{row["name"]} · Sent {i} tab{"s" if i != 1 else ""} to Chrome.')
                return
            self.hud.progress(checklist(job))
            try:process = launch_tab(tabs[i])
            except (OSError, ValueError) as exc:
                done(f'Could not open Chrome. {exc}', 'error'); return
            def dispatched():
                if self.tab_job is not job:return
                if process.poll() not in (None, 0):
                    done(f'Chrome could not open {job["steps"][i]}.', 'error'); return
                job['index'] += 1
                advance()
            self.root.after(420, dispatched)
        advance()

    def finish_tabs(self):
        if not self.tab_job:return
        self.tab_job = None
        self.hud.set_busy(False)
        if self.session:self.hud.set_state('listening')
        else:
            self.glow.hide()
            self.hud.close()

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
        The microphone opens for Live or explicitly enabled idle shortcuts."""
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

    def start_speech(self, idle_names=None):
        if self.closed or (not self.session and not idle_names):return
        self.listen_id = uuid.uuid4().hex
        msg = {'type': 'listen', 'device': self.settings.get('input_device_name', ''), 'listen_id': self.listen_id}
        if idle_names:msg['idle_names'] = idle_names
        self.speech = bool(self.ensure_hearing() and self.write(self.hearing, msg))

    def stop_speech(self):
        self.listen_id = None
        if self.speech:self.write(self.hearing, {'type': 'pause'})
        self.speech = False

    # ---- speech: understanding -----------------------------------------------
    def on_words(self, text, confidence, grammar):
        if not text:return
        if self.hud.approval and not self.hud.approval.get('voice', True):
            action = live_intent(text, confidence)[0]
            if action in ('stop', 'live_off'):self.hud.answer_approval(False)
            if action == 'live_off':
                self.end_session('voice: stop listening')
                if self.settings.get('idle_listening'):self.toggle_standby()
            return
        if self.hud.approval and self.confirmation_id:
            action, _ = live_intent(text, confidence, '', True, False)
            if action not in ('approve', 'deny', 'stop'):action = self.approval_reply(text)
            self.slog('approval_reply', text=text, action=action)
            if action in ('approve', 'deny', 'stop'):self.hud.answer_approval(action == 'approve')
            else:self.hud.caption('Say “yes” or “no” (or click Allow / Cancel)')
            return
        action, _ = live_intent(text, confidence)
        if self.tab_job:
            if action in ('stop', 'live_off'):self.finish_tabs()
            if action != 'live_off':return
        if action == 'stop':
            self.cancel_next()
            self.plan = self.pending = self.replanning = None
            self.queue.clear(); self.pending_intent.clear(); self.utterances.clear()
            self.interrupt(); self.hud.caption('Stopped'); return
        if action == 'live_off':
            self.end_session('voice: stop listening')
            if self.settings.get('idle_listening'):self.toggle_standby()
            return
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
            if self.routine_request(text, confidence):continue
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
        plan = pending.get('plan')
        if plan and not self.busy and not self.hud.approval:  # the answer finishes that step, then the plan goes on
            self.plan = plan
            if not self.takeover:self.grant_takeover()
            self.start_task(follow, 'drive', plan['drive_depth']); return True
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
        browser = browser_request(request)
        if browser and confidence >= .75 and (request != text.strip() or (grammar == 'neural' and browser[2])):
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
        self.session_submit(request, kind, event.get('depth'), when=when, steps=event.get('steps'), report=event.get('report'))

    # ---- tasks ---------------------------------------------------------------
    @property
    def busy(self):return self.run_id is not None or self.tab_job is not None or self.replanning is not None

    def session_submit(self, text, kind=None, depth=None, when='now', steps=None, routine=None, report=False):
        text = strip_wake(text.strip()) or text.strip()
        if not text or not self.session:return
        if self.hud.approval:
            self.hud.caption('Choose Allow or Cancel first'); return
        self.hud.caption(text)
        answer = None if routine else local_answer(text)
        if answer:  # time, date, sums: no model, no screen
            self.hud.card_begin(); self.hud.card_done(answer); return
        if self.busy and when == 'after':  # a further request waits for the current task
            self.queue.append((text, kind, depth, steps, report))
            self.slog('queued', text=text, behind=self.last_request)
            self.hud.caption('Next: ' + '  ·  '.join(item[0] for item in self.queue)[-90:]); return
        if self.busy:  # a correction replaces the current task (and the rest of its plan)
            self.plan = None
            if self.replanning and not self.run_id:self.replanning = None  # nothing runs: the plan being repaired is dropped
            else:
                self.pending = (text, kind, depth, steps, report); self.interrupt(); return
        kind = kind or route(text, True)
        self.last_request = text
        self.work_at = None  # a new request: its answer goes where its own work happens, or beside the star
        self.teachable = None
        if not self.takeover:self.grant_takeover()
        if kind == 'act' and steps and (routine or len(steps) > 1 or report):
            # Several actions: one step at a time, each checked on screen before the next. What a step finds is
            # passed on to the next ones; a reading plan ends with an answer written from it.
            self.plan = {'goal': text, 'steps': steps, 'index': 0, 'depth': depth, 'routine': routine,
                         'report': bool(report) and not routine, 'findings': [], 'replans': 0,
                         'id': uuid.uuid4().hex}  # the worker knows the tabs this plan opened by it
            # A reading plan clicks with the fast model; only its final answer uses the request's depth.
            self.plan['drive_depth'] = 'fast' if self.plan['report'] else depth
            self.slog('plan', goal=text, steps=steps, report=self.plan['report'])
            self.start_task(steps[0], 'drive', self.plan['drive_depth'])
            return
        self.plan = None
        self.start_task(text, {'act': 'drive', 'guide': 'guide'}.get(kind, 'chat'), depth)

    def start_task(self, text, mode, depth=None, compose=None):
        """compose: for a chat run, the notes of a finished reading plan to answer from (text is then its goal)."""
        if not self.session:return
        self.last_status = None
        # Fast requests go to the API model; deep thinking goes to the Codex subscription.
        self.task_depth = depth if depth in ('fast', 'deep') else request_depth(text)
        chain = self.chain()
        rid = self.run_id = uuid.uuid4().hex
        self.runs[rid] = {'mode': mode, 'text': '', 'request': text, 'compose': compose,
                          'step': self.plan['index'] if self.plan and mode != 'chat' else None}
        self.card_run = None
        self.hud.set_busy(True); self.hud.set_state('thinking'); self.set_star('working')
        self.hud.set_step(f"{self.plan['index'] + 1}/{len(self.plan['steps'])}" if self.plan else None)
        self.slog('task', mode=mode, depth=self.task_depth, model=chain[0], text=text,
                  plan_step=f"{self.plan['index'] + 1}/{len(self.plan['steps'])}" if self.plan else None)
        if self.plan and len(self.plan['steps']) > 1:self.hud.progress(checklist(self.plan))
        if mode == 'chat':
            self.messages = (self.messages + [{'role': 'user', 'content': text}])[-20:]
            payload = {'type': 'chat', 'req': rid, 'mode': 'chat', 'text': text, 'provider': chain[0], 'providers': chain,
                       'messages': self.messages[:-1] + [{'role': 'user', 'content': compose}] if compose else self.messages,
                       'share_screen': True, 'compose': bool(compose)}
            if not (self.ensure_chat_worker() and self.chat_send(payload)):
                self.events.put({'type': 'result', '_run_id': rid, 'status': 'error', 'summary': 'Starfall could not start its chat worker.'})
            return
        payload = {'type': 'run', 'req': rid, 'text': text, 'provider': chain[0], 'providers': chain, 'mode': mode,
                   'target_app': self.target_name(), 'target_hwnd': self.last_target,
                   'session_context': self.context[-4:], 'last_scroll': self.last_scroll}
        if self.plan:payload.update(goal=self.plan['goal'], steps=self.plan['steps'], step=self.plan['index'] + 1,
                                    notebook=notebook(self.plan.get('findings')), plan_id=self.plan.get('id'))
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

    def cancel_next(self):
        if self.next_timer:
            self.root.after_cancel(self.next_timer)
            self.next_timer = None

    def schedule_next(self, request):
        def submit():
            self.next_timer = None
            text, kind, depth, steps, *report = request
            self.session_submit(text, kind, depth, when='after', steps=steps, report=bool(report and report[0]))
        self.cancel_next()
        self.next_timer = self.root.after(60, submit)

    def finish_task(self, rid):
        """The worker is done with this task: start whatever is waiting."""
        record = self.runs.pop(rid, {})
        if rid != self.run_id:return
        self.run_id = None
        self.hud.set_busy(False)
        if not self.session:return
        self.set_star('listening')
        self.hud.set_step(None)
        self.hud.set_state('thinking')   # until we know nothing else follows
        if self.pending:
            self.schedule_next(self.pending)
            self.pending = None
            return
        plan = self.plan
        routine = plan and plan.get('routine')
        if plan and self.last_status != 'done':plan['uncertain'] = True
        if plan and self.last_status == 'unverified':plan.setdefault('unverified', set()).add(plan['index'])
        hiccup = self.last_status == 'error' or (self.last_status == 'stopped' and 'failed' in str(getattr(self, 'last_summary', '')))
        if plan and not routine and hiccup and plan['index'] not in plan.setdefault('retried', set()):
            # A hiccup (the model returned nothing, a page was slow): try this step once more.
            plan['retried'].add(plan['index'])
            self.slog('retry_step', number=plan['index'] + 1)
            self.root.after(300, lambda: self.plan is plan and self.start_task(plan['steps'][plan['index']], 'drive', plan['drive_depth']))
            return
        proceed = self.last_status == 'done' or (not routine and self.last_status == 'unverified')
        if plan and proceed and plan['index'] + 1 < len(plan['steps']):
            plan['index'] += 1
            self.root.after(60, lambda: self.plan is plan and self.start_task(plan['steps'][plan['index']], 'drive', plan['drive_depth']))
            return
        if plan and proceed and plan.get('report'):
            self.compose(plan); return
        if plan and not proceed:
            # A step failed or asked you something: find another way from the screen as it is now, at most twice;
            # otherwise the rest waits for you instead of running blind.
            if self.last_status != 'asked':
                reason = self.last_summary if self.last_status else 'No result received.'
                if (not routine and self.last_status in REPLAN_ON and not record.get('denied')
                        and plan.get('replans', 0) < MAX_REPLANS):
                    self.replan(plan, reason); return
                if self.stop_plan(plan, reason):return
        elif self.last_status == 'done' and record.get('mode') == 'drive':
            if routine:
                try:self.routines.update(routine, 'used')
                except OSError:self.hud.card_done('Finished, but could not update Memory.', 'error')
            elif not (plan and plan.get('uncertain')) and 'You asked the user:' not in record['request']:
                self.teachable = list(plan['steps']) if plan else [record['request']]
        self.plan = None
        self.hud.set_state('listening')
        if self.queue:
            self.schedule_next(self.queue.pop(0))

    def stop_plan(self, plan, reason):
        """Say where the plan stopped. A reading plan that found something still answers with what it has:
        True when that answer is on its way."""
        step = plan['steps'][plan['index']]
        if plan.get('report') and plan.get('findings'):
            self.compose(plan, (step, reason)); return True
        self.hud.card_done(f"Stopped · {step[:90]}\n{reason}", 'error', self.answer_at())
        return False

    def compose(self, plan, failed=None):
        """A reading plan is done: answer the request from what its steps noted (the model of the task's depth)."""
        self.plan = None
        request = compose_request(plan, failed)
        self.root.after(60, lambda: not self.busy and self.session and self.start_task(plan['goal'], 'chat', plan['depth'], compose=request))

    def replan(self, plan, reason):
        """A step failed after its retry: the fast model sees the screen now and writes the remaining steps."""
        plan['replans'] = plan.get('replans', 0) + 1
        plan['trouble'] = reason
        rid = self.replanning = 'pln-' + uuid.uuid4().hex
        self.hud.set_busy(True); self.hud.set_state('thinking'); self.set_star('working')
        self.hud.caption('Finding another way…')
        message = {'type': 'replan', 'req': rid, 'provider': self.fast_model(), 'text': replan_request(plan, reason),
                   'limit': max_steps(plan['depth']), 'share_screen': True}
        if not (self.ensure_chat_worker() and self.chat_send(message)):
            self.replanned({'req': rid, 'error': 'the chat worker is not running'}); return
        self.root.after(25000, lambda: self.replanning == rid and self.replanned({'req': rid, 'error': 'no reply in 25 s'}))

    def replanned(self, event):
        if event.get('req') != self.replanning:return
        self.replanning = None
        plan = self.plan
        self.hud.set_busy(False)
        if not plan or not self.session:return
        steps, index = event.get('steps'), plan['index']
        self.slog('replan', number=plan['replans'], failed=plan['steps'][index], reason=str(plan.get('trouble'))[:200],
                  steps=steps, give_up=event.get('give_up'), error=event.get('error'), ms=event.get('ms'))
        if steps:
            plan['steps'] = plan['steps'][:index] + steps
            plan['retried'] = {i for i in plan.get('retried', ()) if i < index}
            self.start_task(plan['steps'][index], 'drive', plan['drive_depth'])
            return
        reason = plan.get('trouble') or 'It did not work.'
        if event.get('give_up'):reason = f"{reason}\n{event['give_up']}"
        if self.stop_plan(plan, reason):return
        self.plan = None
        self.set_star('listening'); self.hud.set_state('listening')
        if self.queue:self.schedule_next(self.queue.pop(0))

    def task_event(self, event, kind):
        rid = event.get('_run_id')
        record = self.runs.get(rid)
        if record is None or rid != self.run_id:return
        hud = self.hud
        if kind == 'status':
            status = event.get('text', '')
            if status not in ('Working', 'Thinking', 'Planning', 'Guiding', ''):hud.caption(status)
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
        elif kind == 'drawing' and event.get('verb') != 'answer':hud.draw(event)  # answers come as `say`
        elif kind == 'confirm':self.ask_approval(event)
        elif kind == 'confirm_closed':
            if self.confirmation_id == event.get('id') and hud.approval:hud.dismiss_card(); self.confirmation_id = None
        elif kind in ('chat_partial', 'chat_delta', 'say'):
            if kind == 'chat_partial':record['text'] = event.get('text', '')
            else:record['text'] += ('\n\n' if record['text'] else '') + event.get('text', '')
            if event.get('at'):record['at'] = event['at']  # `answer X Y "..."`: about that place on screen
            if record['mode'] == 'chat' and not record.get('compose') and record['text'].lstrip().startswith('ACT'):return  # becomes a task, not an answer
            if self.card_run != rid:self.card_run = rid; hud.card_begin()
            hud.card_stream(record['text'] or '…', self.answer_at(record))
        elif kind == 'result':
            state = event.get('status', 'error')
            summary = str(event.get('summary') or event.get('error') or state)
            self.slog('result', mode=record['mode'], status=state, text=summary[:200])
            self.last_status = state
            self.last_summary = summary
            handed = re.match(r'\s*ACT:\s*(.+)', record['text'] or summary, re.S) if record['mode'] == 'chat' and not record.get('compose') else None
            if handed:  # the answering model says this is something to do: do it, no modes
                instruction = ' '.join(handed[1].split())[:300]
                self.slog('handed_over', text=instruction)
                if self.card_run == rid:hud.dismiss_card()
                self.pending = (instruction, 'act', None, None, False)
                self.finish_task(rid)
                return
            if record['mode'] == 'chat':
                text = record['text'] or 'Stopped.' if state == 'stopped' else summary
                if record.get('compose') and state == 'error':  # no model to write it up: the notes themselves
                    text = f"{summary}\n\nWhat I noted:\n{record.get('compose').split(chr(10), 2)[-1]}"
                if state == 'done':self.messages.append({'role': 'assistant', 'content': text})
            else:
                if self.plan and record.get('step') is not None:
                    add_finding(self.plan, record['request'], state, summary, event.get('notes'))
                text = record['text'] if record['text'] and summary in record['text'] else \
                    (record['text'] + '\n\n' if record['text'] else '') + summary
                if self.context:self.context[-1]['result'] = summary
                if state == 'asked':  # the task asks you something ("Play it?"); your reply continues it
                    self.awaiting_reply = {'question': summary, 'request': record['request'], 'mode': record['mode'], 'at': time.monotonic(),
                                           'plan': self.plan if self.plan and not self.plan.get('routine') else None}
            advancing = (self.plan and (self.plan['index'] + 1 < len(self.plan['steps']) or self.plan.get('report')) and
                         (state == 'done' or (state == 'unverified' and not self.plan.get('routine'))))
            if not advancing:
                if self.card_run != rid:hud.card_begin()
                hud.card_done(text, 'answer' if state in ('done', 'unverified', 'asked') else 'error', self.answer_at(record))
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
            if not value and rid in self.runs:self.runs[rid]['denied'] = True  # no replanning around your "no"
            self.hud.set_state('acting' if value else 'listening')
            if value and self.plan and len(self.plan['steps']) > 1:self.hud.progress(checklist(self.plan))
        self.hud.ask(event['summary'], event.get('reason', ''), answer, event.get('timeout_s', 55))

    def target_position(self, event):
        display = event.get('display') or {}
        x = display.get('width_pt', self.root.winfo_screenwidth()) / max(1, event['width'])
        y = display.get('height_pt', self.root.winfo_screenheight()) / max(1, event['height'])
        return display.get('x', 0) + event['x'] * x, display.get('y', 0) + event['y'] * y

    def answer_at(self, record=None):
        """Where an answer card goes (screen pixels): the place the brain said it is about, else where this
        request last worked, else None (beside the star)."""
        return (record or {}).get('at') or self.work_at

    def motion(self, item):
        """glide / aim / act / typing / pilot_end, straight from the desktop worker's reader thread to the face:
        no wait for the Tk loop, and the pipe keeps their order. Only the current task's, during a session."""
        rid = item.get('_run_id')
        if not self.session or rid is None or rid != self.run_id:return
        if item['type'] == 'aim' and item.get('at'):self.work_at = item['at']
        self.hud.motion(item['type'], **{k: v for k, v in item.items() if k != 'type'})

    # ---- models ----------------------------------------------------------------
    def fast_model(self):
        """The quick model: the chosen API model if it has a key, or the chosen local model; else any API model
        with a key. A local server that is not running fails over to the deep model like any outage."""
        env = models.worker_env()
        for spec in [self.settings.get('fast_model', '')] + [spec for _, spec, _, kind in models.CATALOG if kind == 'api']:
            if spec and models.vendor(spec) in API_VENDORS + LOCAL_VENDORS and models.usable(spec, env):return spec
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
                                encoding='utf-8', creationflags=NO_WINDOW, bufsize=1,
                                env=models.worker_env(local_urls=self.settings.get('local_urls')))
        def read():
            for line in proc.stdout:
                try:item = json.loads(line)
                except ValueError:continue
                req = str(item.get('req') or '')
                if req and not req.startswith(('test-', 'stt-', 'int-', 'pln-')):item['_run_id'] = req
                if item.get('type') in MOTION:  # the pointer's trail and aim: to the face now, not via the Tk loop
                    try:self.motion(item)
                    except Exception:pass  # showing motion never stops the worker's messages
                    continue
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
        # Idle Starfall keeps only the fast model's HTTPS connection warm (no process). The deep model's Codex
        # app-server starts when a session starts and stops when it ends (warm_deep / cool_deep).
        self.chat_send({'type': 'warm', 'provider': self.fast_model()})
        if self.session:self.warm_deep()
        return self.chat_worker

    def chat_send(self, message):return self.write(self.chat_worker, message)

    def ensure_desktop_worker(self):
        if self.closed:return None
        if self.desktop_worker and self.desktop_worker.poll() is None:return self.desktop_worker
        try:self.desktop_worker = self.worker('--desktop-server', 'desktop_worker_exited')
        except OSError:return None
        self.desktop_share = self.takeover
        # Steps run on the fast model first (reading plans always do): warm that one. A deep step starts its
        # Codex app-server when it needs it, instead of every session paying for one.
        self.desktop_send({'type': 'start', 'screen': self.desktop_share, 'provider': self.fast_model()})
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
        # Every 30 ms while something runs; idle (only a click or a relaunch can arrive) every 50 ms.
        if not self.closed:self.root.after(30 if self.session or self.tab_job else 50, self.poll)

    def handle(self, event):
        kind = event.get('type')
        if 'listen_id' in event and event['listen_id'] != self.listen_id:return
        if kind in ('shortcut', 'pause_idle'):
            if (self.listen_id and event.get('listen_id') == self.listen_id and not self.session
                    and self.speech and self.settings.get('idle_listening') is True):
                if kind == 'pause_idle':self.toggle_standby()
                else:self.run_tabs(event.get('key'))
            return
        if kind == 'toggle':self.toggle_session(); return
        if kind == 'emergency_stop':
            self.end_session('Esc twice')
            if self.settings.get('idle_listening'):self.toggle_standby()
            return
        if kind == 'face_answer':self.hud.face_answer(event.get('id'), event.get('value')); return
        if kind == 'face_menu':
            item = event.get('item')
            if item == 'settings':self.settings_window()
            elif item == 'standby':self.toggle_standby()
            elif item == 'memory':self.open_memory()
            elif item == 'quit':self.quit()
            elif item == 'toggle':self.toggle_session()
            return
        if kind == 'face_exited':self.quit(); return
        if kind == 'face_ready':return
        if str(event.get('req', '')).startswith('test-'):
            if kind == 'result':self.finish_model_test(event)
            return
        if kind == 'intent':self.understood(event)
        elif kind == 'replan':self.replanned(event)
        elif kind == 'transcript':
            if not self.session or not self.speech:return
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
            if not self.session:
                if self.speech:self.set_star('standby')
                return
            self.slog('listening', device=event.get('device'), switched=event.get('switched'))
            if event.get('switched') and self.session:self.hud.caption(f"Listening on {event.get('device')}")
            if not self.busy and self.session:
                self.show_listening()
                if event.get('warming'):self.hud.caption('Getting ready… you can start talking')  # the mic keeps it
                elif self.hud.caption_text.startswith('Getting ready'):self.hud.caption('Listening… just talk')
        elif kind == 'audio_level':self.hud.set_level(event.get('level', 0))
        elif kind == 'ready':
            self.hearing_ready = True
            self.arm_standby()
            if self.session:
                self.show_listening()
                if self.hud.caption_text.startswith('Getting ready'):self.hud.caption('Listening… just talk')
            self.slog('hearing_ready', ms=event.get('ms'), voiceprint=event.get('voiceprint'))
        elif kind == 'ignored':
            self.slog('ignored', why=event.get('why'), score=event.get('score'), seconds=event.get('seconds'))
            self.settle()
        elif kind == 'error':
            if not self.session:
                self.stop_speech(); self.set_star('idle')
            self.slog('hearing_error', message=event.get('message'))
            if self.session:self.hud.caption(str(event.get('message', 'Hearing problem'))[:90])
        elif kind == 'hearing_exited':
            if self.hearing and self.hearing.pid == event.get('pid'):self.hearing = None; self.hearing_ready = False
            if not self.session and self.speech:
                self.stop_speech(); self.set_star('idle')
            if self.session and self.speech:self.speech = False; self.root.after(1000, self.start_speech)  # restart and keep listening
        elif kind == 'chat_worker_exited':
            current = self.chat_worker and self.chat_worker.pid == event.get('pid')  # not one Settings retired
            if current:self.chat_worker = None
            record = self.runs.get(self.run_id)
            if current and record and record['mode'] == 'chat':
                self.events.put({'type': 'result', '_run_id': self.run_id, 'status': 'error', 'summary': 'The chat worker stopped. Say it again.'})
        elif kind == 'desktop_worker_exited':
            if self.desktop_worker and self.desktop_worker.pid == event.get('pid'):self.desktop_worker = None; self.desktop_share = None
            record = self.runs.get(self.run_id)
            if record and record['mode'] != 'chat':
                rid = self.run_id
                self.hud.motion('pilot_end')  # the worker died mid-run: no pilot_end of its own follows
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
        """Remember the app you were using: tasks act there. Checked every 180 ms in a session; idle, every
        600 ms (a session switches to 180 ms within 0.6 s, long before a spoken request has ended)."""
        u = ctypes.windll.user32
        u.GetForegroundWindow.restype = wintypes.HWND
        hwnd = u.GetForegroundWindow()
        pid = wintypes.DWORD()
        u.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value and pid.value != os.getpid():self.last_target = hwnd
        if not self.closed:self.root.after(180 if self.session else 600, self.track_focus)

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
        saved_urls = self.settings.get('local_urls') or {}
        label('Fast model: opening, clicking, typing, short answers (an API model or a local one)')
        fast = ttk.Combobox(win, values=api); fast.set(self.settings.get('fast_model', '')); fast.pack(fill='x', padx=24, pady=(0, 10))
        label('Deep model: research, comparing, writing, planning')
        deep = ttk.Combobox(win, values=['chatgpt:default'] + api); deep.set(self.settings.get('deep_model', 'chatgpt:default'))
        deep.pack(fill='x', padx=24, pady=(0, 14))
        label('Local models: Ollama or LM Studio on this PC. Their models join the lists above.', pady=(0, 6))
        local = tk.Frame(win, bg=BG); local.pack(fill='x', padx=24)
        addresses = {}
        for row, (v, title) in enumerate((('ollama', 'Ollama'), ('lmstudio', 'LM Studio'))):
            tk.Label(local, text=title, bg=BG, fg=TEXT, width=14, anchor='w').grid(row=row, column=0, sticky='w', pady=3)
            entry = addresses[v] = tk.Entry(local, bg=PANEL, fg=TEXT, insertbackground=ACCENT, relief='flat', width=30)
            entry.insert(0, saved_urls.get(v) or models.LOCAL_SERVERS[v]); entry.grid(row=row, column=1, padx=6, ipady=3, sticky='w')
        found = tk.Label(local, bg=BG, fg=DIM, anchor='w', font=('Segoe UI', 9))
        found.grid(row=2, column=0, columnspan=3, sticky='w', pady=(2, 0))
        def find_local():
            """Ask each server for its models (a quick local request): they join both lists."""
            specs, notes = [], []
            for v, entry in addresses.items():
                names = models.local_models(v, models.local_url(v, entry.get()))
                specs += names or [spec for _, spec, _, kind in models.CATALOG if kind == 'local' and models.vendor(spec) == v]
                notes.append(f"{'Ollama' if v == 'ollama' else 'LM Studio'}: "
                             + (f'{len(names)} model' + ('s' if len(names) != 1 else '') if names else 'not running'))
            fast.configure(values=api + specs); deep.configure(values=['chatgpt:default'] + api + specs)
            found.configure(text='  ·  '.join(notes))
        tk.Button(local, text='Find models', command=find_local, bg=PANEL, fg=TEXT, relief='flat', padx=8).grid(
            row=0, column=2, rowspan=2, padx=2)
        find_local()
        tk.Frame(win, bg=BG, height=10).pack()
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
            old_device, old_urls = self.settings.get('input_device_name'), self.settings.get('local_urls') or {}
            urls = {v: models.local_url(v, entry.get()) for v, entry in addresses.items()}
            urls = {v: url for v, url in urls.items() if url != models.LOCAL_SERVERS[v]}  # only addresses you changed
            self.settings.update(fast_model=fast.get().strip(), deep_model=deep.get().strip() or 'chatgpt:default',
                                 input_device_name='' if mic.get() == default else mic.get(), local_urls=urls)
            self.save()
            if urls != old_urls and not self.session:  # workers read the addresses when they start: start new ones
                proc, self.chat_worker = self.chat_worker, None
                if proc:
                    try:proc.stdin.close()  # EOF: the worker stops and exits
                    except OSError:pass
                    self.ensure_chat_worker()
                self.close_desktop_worker()
            if not self.session and old_device != self.settings['input_device_name']:
                self.stop_speech()
                self.arm_standby()
            self.chat_send({'type': 'warm', 'provider': self.fast_model()})
            if self.session:self.warm_deep()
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
        if not self.model_tests and not self.session:self.cool_deep()  # the test started Codex: not kept idle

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
