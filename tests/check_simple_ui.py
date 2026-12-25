"""The whole app, without workers or a microphone: only the star on screen; the first click asks once;
then it listens, sees the screen and acts with no more questions; tasks route fast -> API and
deep -> Codex; a reply to "Play it?" continues the task; click again to stop; nothing is kept.
Optional screenshot folder as argv[1]."""
import ctypes
import os
from pathlib import Path
import sys
import tempfile
import time
from types import SimpleNamespace
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'desktop'))
ctypes.windll.shcore.SetProcessDpiAwareness(1)
import providers as models
from starfall import Starfall

results = {}
def check(name, ok, detail=''):results[name] = 'passed' if ok else f'FAILED {detail}'
def pump(ui, until, timeout=5):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        ui.root.update()
        if until():return True
        time.sleep(.015)
    return False
def click_star(ui):
    ui.last_toggle = 0  # the double-click guard is for people, not tests
    event = SimpleNamespace(x_root=10, y_root=10)
    ui.press_at = (10, 10, False); ui.star_release(event); ui.root.update()
def shot(name):
    if not shots:return
    from PIL import ImageGrab
    ImageGrab.grab(all_screens=True).save(shots / f'{name}.png')

shots = Path(sys.argv[1]) if len(sys.argv) > 1 else None
if shots:shots.mkdir(parents=True, exist_ok=True); os.environ['STARFALL_CAPTURE_OVERLAY'] = '1'
real_usable = models.usable
models.usable = lambda spec, env=None: models.vendor(spec) in ('anthropic', 'chatgpt') or real_usable(spec, env)
with tempfile.TemporaryDirectory(prefix='starfall-check-', dir=ROOT / 'state') as folder:
    settings = Path(folder) / 'settings.json'
    ui = Starfall(settings)
    ui.settings['fast_model'] = 'anthropic:claude-haiku-5-5'
    chat, desktop = [], []
    ui.ensure_chat_worker = ui.ensure_desktop_worker = lambda: True
    heard, logged = [], []
    ui.slog = lambda step, **data: logged.append((step, data))
    ui.ensure_hearing = lambda: True
    ui.write = lambda proc, m: heard.append(m) or True
    ui.chat_send = lambda m: chat.append(m) or True
    ui.desktop_send = lambda m: desktop.append(m) or True
    try:
        pump(ui, lambda: False, .3)
        check('only_the_star', ui.root.state() == 'withdrawn' and ui.star.state() == 'normal' and not ui.hud.is_open)
        # 1. first click: one permission card, nothing listening yet
        click_star(ui); pump(ui, lambda: False, .5); shot('1-permission')
        check('first_click_asks_once', ui.session and ui.hud.approval is not None and not ui.speech and not heard)
        ui.hud.answer_approval(True); ui.root.update(); shot('2-listening')
        check('allow_starts_everything', heard and heard[-1]['type'] == 'listen' and ui.speech and ui.takeover and ui.settings['all_allowed'], heard)
        # 1a. the star says what it is doing: getting ready while the edges light up, then listening, hearing, thinking
        check('start_glow_and_getting_ready', ui.hud.state == 'ready' and ui.glow.timer is not None, (ui.hud.state, ui.glow.alpha))
        ui.handle({'type': 'ready', 'ms': 1, 'voiceprint': False})
        pump(ui, lambda: ui.hud.state == 'listening' and ui.glow.timer is None, 3); shot('2b-listening')
        check('then_listening_with_steady_glow', ui.hud.state == 'listening' and 0 < ui.glow.alpha < 255, (ui.hud.state, ui.glow.alpha))
        ui.handle({'type': 'speaking', 'on': True}); ui.handle({'type': 'audio_level', 'level': 80}); pump(ui, lambda: False, .25)
        shot('2c-hearing')
        check('hearing_while_you_talk', ui.hud.state == 'hearing', ui.hud.state)
        ui.handle({'type': 'speaking', 'on': False}); pump(ui, lambda: False, .15); shot('2d-thinking')
        check('thinking_as_soon_as_you_stop', ui.hud.state == 'thinking', ui.hud.state)
        ui.handle({'type': 'ignored', 'why': 'not your voice', 'score': .1, 'seconds': 1})
        check('back_to_listening_when_nothing_follows', ui.hud.state == 'listening', ui.hud.state)
        check('star_ignores_your_pointer', not hasattr(ui.hud, 'covers'))
        # 1b. what the local hearing worker hears goes straight to understanding
        ui.handle({'type': 'transcript', 'text': 'Starfall, open YouTube.', 'confidence': .95})
        run = desktop[-1] if desktop else {}
        check('heard_words_start_tasks', run.get('text') == 'open YouTube.' or run.get('text') == 'open YouTube', run)
        check('task_starts_thinking', ui.hud.state == 'thinking', ui.hud.state)
        ui.handle({'type': 'command', '_run_id': ui.run_id, 'line': 'open "youtube"'}); pump(ui, lambda: False, .15); shot('2e-working')
        check('acting_shows_working', ui.hud.state == 'working', ui.hud.state)
        # 1c. the Tk fallback makes its drawing overlay only when something is drawn
        check('fallback_overlay_only_when_drawing', ui.hud.renderer is None and not hasattr(ui, 'overlay'))
        ui.handle({'type': 'drawing', '_run_id': ui.run_id, 'verb': 'box', 'args': {'x': 10, 'y': 10, 'w': 50, 'h': 20},
                   'width': 1280, 'height': 720, 'display': None})
        ui.hud.motion('aim', at=[5, 5], rect=None, verb='click', label='Search')  # no-op here: the real pointer shows it
        check('fallback_draws_on_its_overlay', ui.hud.renderer is not None and ui.hud.renderer.items, ui.hud.renderer)
        ui.handle({'type': 'exited', '_run_id': ui.run_id}); ui.root.update()
        # 2. tasks start at once; fast -> API, deep -> Codex, each the other's fallback
        ui.understand('open YouTube', .95, 'neural')
        run = desktop[-1] if desktop else {}
        check('instant_command_no_model_call', run.get('mode') == 'drive' and not any(m.get('type') == 'intent' for m in chat), run)
        check('fast_goes_to_api', run.get('providers') == ['anthropic:claude-haiku-5-5', 'chatgpt:default'], run.get('providers'))
        ui.handle({'type': 'result', '_run_id': ui.run_id, 'status': 'done', 'summary': 'Opened YouTube'})
        ui.handle({'type': 'exited', '_run_id': ui.run_id}); ui.root.update()
        check('task_finishes', not ui.busy and 'Opened YouTube' in ui.hud.card_text)
        ui.session_submit('research the best laptops under 80k and compare them', 'answer')
        ask = chat[-1]
        check('deep_goes_to_codex', ask.get('type') == 'chat' and ask['providers'][0] == 'chatgpt:default', ask.get('providers'))
        ui.handle({'type': 'chat_partial', '_run_id': ui.run_id, 'text': 'Here are three…'}); ui.root.update()
        check('answers_stream_into_the_card', ui.hud.card_text == 'Here are three…')
        ui.handle({'type': 'result', '_run_id': ui.run_id, 'status': 'done', 'summary': 'Here are three laptops.'})
        check('chat_finishes_and_is_remembered_for_the_session', not ui.busy and ui.messages[-1]['role'] == 'assistant')
        # 3. a task that asks; the spoken reply continues it
        ui.session_submit('play MrBeast latest video', 'act')
        ui.handle({'type': 'result', '_run_id': ui.run_id, 'status': 'asked', 'summary': 'Play it?'})
        ui.handle({'type': 'exited', '_run_id': ui.run_id})
        ui.understand('yes', .95, 'neural')
        check('spoken_reply_continues_the_task', 'The user answered: "yes"' in desktop[-1].get('text', ''), desktop[-1].get('text'))
        ui.handle({'type': 'exited', '_run_id': ui.run_id})
        # 4. approvals for risky steps: in the card, answered by voice
        ui.session_submit('email Sam the report', 'act'); rid = ui.run_id
        ui.handle({'type': 'confirm', '_run_id': rid, 'id': 'c1', 'summary': 'Send the email?'}); ui.root.update()
        ui.on_words('Starfall, yes', .95, 'neural')
        sent = [m for m in desktop if m.get('type') == 'confirm']
        check('approval_by_voice', sent and sent[-1]['approved'] is True and sent[-1]['req'] == rid, sent)
        # 5. a new request while busy replaces the current task
        ui.session_submit('open Notepad', 'act')
        check('new_request_stops_the_old_one', desktop[-1] == {'type': 'stop', 'req': rid} and ui.pending, desktop[-1])
        ui.handle({'type': 'exited', '_run_id': rid}); pump(ui, lambda: ui.busy, 1)
        check('then_runs_the_new_one', desktop[-1].get('text') == 'open Notepad')
        # 5b. speaking while it works: a new command waits its turn; a correction replaces; order is kept
        busy_rid = ui.run_id
        stops = lambda: [m for m in desktop if m.get('type') == 'stop']
        before_stops = len(stops())
        ui.on_words('new tab', .95, 'neural')
        check('command_while_busy_waits', len(stops()) == before_stops and ui.queue and ui.queue[-1][0] == 'new tab', ui.queue)
        ui.on_words('no, open Edge instead', .95, 'neural')
        intent = [m for m in chat if m.get('type') == 'intent'][-1]
        ui.on_words('scroll down', .95, 'neural')   # said after the correction: must wait for it
        check('order_kept_while_model_thinks', len(ui.queue) == 1 and len(ui.utterances) == 1, (ui.queue, list(ui.utterances)))
        ui.handle({'type': 'intent', 'req': intent['req'], 'for_me': True, 'route': 'act', 'request': 'open Edge', 'timing': 'now'})
        check('correction_replaces_task', len(stops()) == before_stops + 1 and ui.pending and 'Edge' in ui.pending[0], ui.pending)
        check('then_the_next_sentence', not ui.utterances and ui.queue[-1][0] == 'scroll down', ui.queue)
        ui.handle({'type': 'exited', '_run_id': busy_rid}); pump(ui, lambda: ui.busy, 1)
        check('correction_runs_first', 'Edge' in desktop[-1].get('text', ''), desktop[-1].get('text'))
        ui.queue.clear(); ui.handle({'type': 'exited', '_run_id': ui.run_id}); ui.root.update()
        # 5c. a multi-step request runs as steps, each knowing the goal and what the earlier ones found;
        # a step that fails after its retry gets a new plan from the fast model, at most twice
        ui.on_words('search for MrBeast on YouTube and open his channel', .95, 'neural')
        intent = [m for m in chat if m.get('type') == 'intent'][-1]
        steps = ['Open YouTube', 'Click YouTube\'s search box, type MrBeast and press Enter', 'Click the MrBeast channel in the results']
        ui.handle({'type': 'intent', 'req': intent['req'], 'for_me': True, 'route': 'act', 'request': 'search MrBeast on YouTube and open his channel',
                   'steps': steps, 'timing': 'now'})
        first = desktop[-1]
        check('plan_step_1', first.get('text') == 'Open YouTube' and first.get('step') == 1 and first.get('steps') == steps
              and '➜   Open YouTube' in ui.hud.caption_text, (first, ui.hud.caption_text))
        check('checklist_shows_pending_steps', ui.hud.step == '1/3' and '·   Click' in ui.hud.note_text, ui.hud.step)
        ui.handle({'type': 'result', '_run_id': ui.run_id, 'status': 'done', 'summary': 'YouTube is open', 'notes': ['Signed in as Sam']})
        ui.handle({'type': 'exited', '_run_id': ui.run_id}); pump(ui, lambda: desktop[-1].get('step') == 2, 1)
        check('plan_step_2', desktop[-1].get('step') == 2 and 'search box' in desktop[-1].get('text', '')
              and ui.hud.note_text.startswith("✓   Open YouTube\n➜   Click"), desktop[-1])
        check('findings_carry_forward', 'YouTube is open' in desktop[-1].get('notebook', '')
              and 'Signed in as Sam' in desktop[-1].get('notebook', ''), desktop[-1].get('notebook'))
        runs_before = len(desktop)
        ui.handle({'type': 'result', '_run_id': ui.run_id, 'status': 'error', 'summary': 'the planner returned no text'})
        ui.handle({'type': 'exited', '_run_id': ui.run_id}); pump(ui, lambda: len(desktop) > runs_before, 1)
        check('failed_step_is_retried_once', len(desktop) > runs_before and desktop[-1].get('step') == 2 and ui.plan, desktop[-1])
        def fail_twice(why):  # the step fails, is retried once, and fails again
            for _ in range(2):
                runs = len(desktop)
                ui.handle({'type': 'result', '_run_id': ui.run_id, 'status': 'error', 'summary': why})
                ui.handle({'type': 'exited', '_run_id': ui.run_id}); pump(ui, lambda: len(desktop) > runs, .5)
        replans = lambda: [m for m in chat if m.get('type') == 'replan']
        ui.handle({'type': 'result', '_run_id': ui.run_id, 'status': 'error', 'summary': 'No search box found'})
        ui.handle({'type': 'exited', '_run_id': ui.run_id}); pump(ui, lambda: False, .1)
        ask = replans()[-1] if replans() else {}
        check('failed_step_asks_for_a_new_plan', len(replans()) == 1 and ask['provider'] == 'anthropic:claude-haiku-5-5'
              and ask['share_screen'] and 'No search box found' in ask['text'] and 'YouTube is open' in ask['text']
              and ui.plan and ui.busy and ui.run_id is None, ask)
        new = ['Open youtube.com/results?search_query=MrBeast', 'Click the MrBeast channel in the results']
        ui.handle({'type': 'replan', 'req': ask.get('req'), 'steps': new, 'ms': 900})
        check('new_plan_runs_from_the_failed_step', desktop[-1].get('step') == 2 and desktop[-1].get('text') == new[0]
              and desktop[-1].get('steps') == [steps[0]] + new and ui.hud.note_text.startswith('✓   Open YouTube\n➜   Open youtube.com')
              and any(step == 'replan' and data['steps'] == new for step, data in logged), (desktop[-1], ui.hud.note_text))
        fail_twice('The results page did not load')
        check('second_replan', len(replans()) == 2 and desktop[-1].get('text') == new[0], len(replans()))
        ui.handle({'type': 'replan', 'req': replans()[-1]['req'], 'steps': ['Open YouTube and search for MrBeast']})
        fail_twice('Still no results')
        check('replan_limit_then_stop', len(replans()) == 2 and ui.plan is None and not ui.busy
              and ui.hud.card_text == 'Stopped · Open YouTube and search for MrBeast\nStill no results', ui.hud.card_text)
        # 5c2. going round in circles is not retried: a new plan, or why not
        ui.session_submit('sign in to YouTube and like the video', 'act', steps=['Open YouTube', 'Like the video'])
        ui.handle({'type': 'result', '_run_id': ui.run_id, 'status': 'stuck', 'summary': '', 'error': 'Going round in circles: the same click'})
        ui.handle({'type': 'exited', '_run_id': ui.run_id}); pump(ui, lambda: False, .1)
        check('stuck_step_replans_without_retry', len(replans()) == 3 and desktop[-1].get('text') == 'Open YouTube', len(replans()))
        ui.handle({'type': 'replan', 'req': replans()[-1]['req'], 'give_up': 'YouTube wants you to sign in first.'})
        check('give_up_says_why', ui.plan is None and not ui.busy and ui.hud.card_text ==
              'Stopped · Open YouTube\nGoing round in circles: the same click\nYouTube wants you to sign in first.', ui.hud.card_text)
        # 5c3. your "no" to an approval is not planned around
        ui.session_submit('send the report to Sam', 'act', steps=['Open Gmail', 'Send the report to Sam'])
        ui.handle({'type': 'confirm', '_run_id': ui.run_id, 'id': 'c2', 'summary': 'Send the email?'}); ui.root.update()
        ui.on_words('no', .95, 'neural')
        ui.handle({'type': 'result', '_run_id': ui.run_id, 'status': 'max_turns', 'summary': 'Not sent'})
        ui.handle({'type': 'exited', '_run_id': ui.run_id}); pump(ui, lambda: False, .1)
        check('no_replan_after_your_no', len(replans()) == 3 and ui.plan is None and ui.hud.card_text.startswith('Stopped · Open Gmail'),
              (len(replans()), ui.hud.card_text))
        # 5d. an answer that is really an action becomes a task: no "modes"
        ui.session_submit('what is this page about', 'answer')
        ui.handle({'type': 'chat_partial', '_run_id': ui.run_id, 'text': 'ACT: Click the Subscribe button'})
        ui.handle({'type': 'result', '_run_id': ui.run_id, 'status': 'done', 'summary': 'ACT: Click the Subscribe button'})
        pump(ui, lambda: desktop[-1].get('text') == 'Click the Subscribe button', 1)
        check('answer_hands_over_actions', desktop[-1].get('text') == 'Click the Subscribe button' and desktop[-1].get('mode') == 'drive'
              and 'ACT' not in ui.hud.card_text, desktop[-1])
        ui.handle({'type': 'exited', '_run_id': ui.run_id}); ui.root.update()
        # 5e. finding something out: the steps read and note, then the answer is written from the notes
        goal = 'compare the iPhone 16 price on Amazon and Flipkart'
        reading = ['Note the name and price of the first iPhone 16 result on Amazon',
                   'Note the name and price of the first iPhone 16 result on Flipkart']
        ui.session_submit(goal, 'act', 'deep', steps=reading, report=True)
        check('reading_plan_clicks_fast', desktop[-1].get('text') == reading[0] and desktop[-1]['providers'][0] != 'chatgpt:default', desktop[-1])
        ui.handle({'type': 'result', '_run_id': ui.run_id, 'status': 'done', 'summary': 'Amazon: iPhone 16 128 GB at Rs 69,900',
                   'notes': ['Amazon, Apple iPhone 16 (128 GB, Black): Rs 69,900']})
        ui.handle({'type': 'exited', '_run_id': ui.run_id}); pump(ui, lambda: desktop[-1].get('step') == 2, 1)
        check('reading_step_2_knows_the_amazon_price', 'Rs 69,900' in desktop[-1].get('notebook', ''), desktop[-1].get('notebook'))
        ui.handle({'type': 'result', '_run_id': ui.run_id, 'status': 'done', 'summary': 'Flipkart: Rs 67,999',
                   'notes': ['Flipkart, Apple iPhone 16 (128 GB, Black): Rs 67,999']})
        check('no_step_card_before_the_answer', 'Flipkart: Rs 67,999' not in ui.hud.card_text, ui.hud.card_text)
        ui.handle({'type': 'exited', '_run_id': ui.run_id}); pump(ui, lambda: chat[-1].get('compose'), 1)
        ask = chat[-1]
        check('reading_plan_composes_an_answer', ask.get('type') == 'chat' and ask.get('compose') and ask['providers'][0] == 'chatgpt:default'
              and 'Rs 69,900' in ask['messages'][-1]['content'] and 'Rs 67,999' in ask['messages'][-1]['content']
              and goal in ask['messages'][-1]['content'], ask)
        ui.handle({'type': 'chat_partial', '_run_id': ui.run_id, 'text': 'ACT: Flipkart is cheaper by Rs 1,901.'})
        ui.handle({'type': 'result', '_run_id': ui.run_id, 'status': 'done', 'summary': 'ACT: Flipkart is cheaper by Rs 1,901.'})
        pump(ui, lambda: False, .15)
        check('answer_shown_in_the_note_never_acted_on', ui.hud.card_text == 'ACT: Flipkart is cheaper by Rs 1,901.' and not ui.busy
              and ui.messages[-2:] == [{'role': 'user', 'content': goal}, {'role': 'assistant', 'content': ui.hud.card_text}],
              (ui.hud.card_text, ui.messages[-2:]))
        # 6. stop: everything ends, nothing kept
        click_star(ui)
        check('click_again_stops', not ui.session and not ui.takeover and not ui.hud.is_open and heard[-1]['type'] == 'pause')
        before = len(desktop)
        ui.handle({'type': 'transcript', 'text': 'open Notepad', 'confidence': .95})
        check('not_listening_when_stopped', len(desktop) == before)
        check('nothing_kept', ui.messages == [] and ui.context == [] and settings.exists()
              and 'Notepad' not in settings.read_text() and 'laptops' not in settings.read_text())
        # 7. next time: no question
        heard.clear(); click_star(ui)
        check('second_click_no_questions', ui.session and ui.hud.approval is None and heard and heard[-1]['type'] == 'listen')
        ui.last_toggle = 0; ui.handle({'type': 'toggle'}); ui.root.update()
        check('hotkeys_toggle_too', not ui.session)
        # 7b. the speech model (~840 MB) is freed a while after a session, and kept while one runs
        class FakeHearing:
            def __init__(self):self.stdin, self.closed = self, False
            def poll(self):return None
            def close(self):self.closed = True
        model = FakeHearing(); ui.hearing, ui.hearing_ready = model, True
        check('speech_model_release_scheduled', ui.release_timer is not None)
        ui.release_hearing()
        check('speech_model_freed_when_idle', model.closed and ui.hearing is None and not ui.hearing_ready
              and ('hearing_released', {}) in logged, logged[-3:])
        model = FakeHearing(); ui.hearing, ui.hearing_ready = model, True
        ui.last_toggle = 0; click_star(ui); ui.release_hearing()
        check('speech_model_kept_in_a_session', ui.session and not model.closed and ui.release_timer is None)
        ui.last_toggle = 0; click_star(ui); ui.settings['idle_listening'] = True; ui.release_hearing()
        check('speech_model_kept_for_idle_listening', not ui.session and not model.closed)
        ui.settings['idle_listening'] = False; ui.hearing = None
    finally:
        try:ui.quit()
        except Exception as exc:results['quit'] = f'FAILED {exc}'

# 8. face mode (starfall-face.exe draws): no Tk overlay at all; the worker's motion reaches the face straight from
# its reader thread, in order, without waiting for the Tk loop; answers are placed where the work is.
import json, queue, subprocess, tkinter as tk
import starfall as app
from face_link import FaceLink

class FaceOut:
    def __init__(self):self.lines = []
    def write(self, text):self.lines.append((time.perf_counter(), json.loads(text)))
    def flush(self):pass
    def sent(self, t=None):return [m for _, m in self.lines if t is None or m.get('t') == t]

FAKE_WORKER = r'''
import json, sys, time
rid = sys.argv[1]
def say(kind, **data):
    print(json.dumps({"type": kind, "req": rid, "sent": time.perf_counter(), **data}), flush=True)
time.sleep(.3)
say("status", text="Working")
for i in range(20):
    say("aim", at=[100 + i, 200], rect=[90, 190, 300, 230], verb="click", label="Search")
    say("glide", to=[100 + i, 200], ms=300)
    say("act", verb="click", at=[100 + i, 200])
    time.sleep(.02)
say("typing", text="hello")
say("pilot_end")
time.sleep(60)  # stays up like the real worker; killed at the end
'''
with tempfile.TemporaryDirectory(prefix='starfall-check-', dir=ROOT / 'state') as folder:
    read_end, write_end = os.pipe()
    out = FaceOut()
    face = FaceLink(queue.Queue(), inp=open(read_end, encoding='utf-8'), out=out).start()
    ui = Starfall(Path(folder) / 'settings.json', face=face)
    ui.settings['all_allowed'] = True
    ui.ensure_chat_worker = lambda: True
    ui.ensure_hearing = lambda: True
    ui.write = lambda proc, m: True
    chat, desktop = [], []
    ui.chat_send = lambda m: chat.append(m) or True
    ui.desktop_send = lambda m: desktop.append(m) or True
    ui.slog = lambda step, **data: None
    real_popen = app.subprocess.Popen
    try:
        toplevels = [w for w in ui.root.winfo_children() if isinstance(w, tk.Toplevel)]
        check('face_mode_has_no_tk_overlay', not toplevels and not hasattr(ui, 'overlay') and not hasattr(ui.hud, 'renderer'),
              toplevels)
        ui.last_toggle = 0; ui.handle({'type': 'toggle'}); ui.root.update()
        ui.session_submit('click the search box', 'act')
        rid = ui.run_id
        # the worker's own reader thread, with a fake worker that writes motion lines
        app.subprocess.Popen = lambda args, **kw: real_popen([sys.executable, '-c', FAKE_WORKER, rid], **kw)
        fake = ui.worker('--desktop-server', 'desktop_worker_exited')
        app.subprocess.Popen = real_popen
        end = time.monotonic() + 6   # the Tk loop is NOT pumped while the motion arrives
        while time.monotonic() < end and not out.sent('pilot_end'):time.sleep(.01)
        motion = [m for m in out.sent() if m.get('t') in ('aim', 'glide', 'act', 'typing', 'pilot_end')]
        order = [m['t'] for m in motion]
        check('motion_forwarded_without_the_tk_loop', len(motion) == 62 and order[:3] == ['aim', 'glide', 'act']
              and order[-2:] == ['typing', 'pilot_end'] and not any(m.get('type') == 'status' for m in out.sent()),
              order[:6])
        check('motion_keeps_its_order', all(order[i:i + 3] == ['aim', 'glide', 'act'] for i in range(0, 60, 3))
              and [m['at'][0] for m in motion if m['t'] == 'act'] == list(range(100, 120)), order)
        check('motion_has_the_contract_fields', motion[0] == {'t': 'aim', 'type': 'aim', 'at': [100, 200], 'rect': [90, 190, 300, 230],
              'verb': 'click', 'label': 'Search', 'sent': motion[0]['sent']}, motion[0])
        delays = sorted((t - m['sent']) * 1000 for t, m in out.lines if m.get('t') in ('aim', 'glide', 'act'))
        results['motion_latency_ms'] = 'passed' if delays and delays[len(delays) // 2] < 15 else f'FAILED {delays[-5:]}'
        print(f'worker -> face motion latency: median {delays[len(delays) // 2]:.2f} ms, max {delays[-1]:.2f} ms over {len(delays)} messages')
        check('work_place_remembered', ui.work_at == [119, 200], ui.work_at)
        pump(ui, lambda: False, .2)
        # answers: a long one is a card where the work is; a short one stays in the note
        table = 'Flipkart is cheaper by Rs 1,901.\n\n| Store | Price |\n|---|---|\n| Amazon | Rs 69,900 |\n| Flipkart | Rs 67,999 |'
        ui.handle({'type': 'result', '_run_id': rid, 'status': 'done', 'summary': table})
        card = out.sent('answer')[-1] if out.sent('answer') else {}
        check('long_answer_is_a_card_at_the_work', card.get('text') == table and card.get('at') == [119, 200]
              and card.get('kind') == 'answer' and card.get('type') == 'answer', card)
        ui.handle({'type': 'exited', '_run_id': rid}); ui.root.update()
        cards = len(out.sent('answer'))
        ui.session_submit('say something short', 'answer')
        check('new_request_forgets_the_place', ui.work_at is None, ui.work_at)
        ui.handle({'type': 'chat_partial', '_run_id': ui.run_id, 'text': 'It is noon.'})
        hidden = out.sent('answer_hide')
        check('old_card_hidden_for_the_new_answer', hidden and hidden[-1]['id'] == card.get('id'), hidden)
        ui.handle({'type': 'result', '_run_id': ui.run_id, 'status': 'done', 'summary': 'It is noon.'})
        check('short_answer_stays_in_the_note', out.sent('note')[-1]['text'] == 'It is noon.' and len(out.sent('answer')) == cards,
              out.sent('note')[-1])
        # `answer X Y "..."` from the brain: the card goes to that place; a plain chat answer goes beside the star
        ui.session_submit('explain this chart', 'act')
        ui.handle({'type': 'say', '_run_id': ui.run_id, 'text': 'Sales rose in March ' * 8, 'at': [640, 300]})
        check('brain_places_its_answer', out.sent('answer')[-1]['at'] == [640, 300], out.sent('answer')[-1])
        ui.handle({'type': 'exited', '_run_id': ui.run_id}); ui.root.update()
        ui.session_submit('tell me about Rust', 'answer')
        ui.handle({'type': 'result', '_run_id': ui.run_id, 'status': 'done', 'summary': 'Rust is a language. ' * 10})
        check('chat_answer_beside_the_star', out.sent('answer')[-1]['at'] is None, out.sent('answer')[-1])
        # drawings go to the face in screen pixels; motion of an old run is dropped
        ui.session_submit('show me the price', 'act')
        ui.handle({'type': 'drawing', '_run_id': ui.run_id, 'verb': 'box', 'args': {'x': 10, 'y': 20, 'w': 100, 'h': 40, 'keep': True},
                   'width': 1280, 'height': 720, 'display': {'x': 0, 'y': 0, 'width_pt': 2560, 'height_pt': 1440}})
        drawn = out.sent('draw')[-1] if out.sent('draw') else {}
        check('drawings_go_to_the_face', drawn.get('args') == {'x': 20, 'y': 40, 'w': 200, 'h': 80} and drawn.get('keep') is True, drawn)
        before = len(out.sent())
        ui.motion({'type': 'aim', '_run_id': 'old-run', 'at': [1, 1], 'rect': None, 'verb': 'click', 'label': 'x'})
        check('stale_motion_dropped', len(out.sent()) == before)
        ui.handle({'type': 'exited', '_run_id': ui.run_id}); ui.root.update()
        ui.last_toggle = 0; ui.handle({'type': 'toggle'}); ui.root.update()
        check('close_clears_the_face', out.sent()[-1].get('t') in ('close', 'button', 'glow') and
              any(m.get('t') == 'draw' and m.get('verb') == 'clear' for m in out.sent()[-6:]), out.sent()[-6:])
    finally:
        app.subprocess.Popen = real_popen
        try:ui.quit()
        except Exception as exc:results['face_quit'] = f'FAILED {exc}'
        if 'fake' in globals():fake.kill()
        os.close(write_end)
models.usable = real_usable
sys.stdout.reconfigure(errors='backslashreplace')
for name, state in results.items():print(f'{state:>8}  {name}')
sys.exit(0 if all(v == 'passed' for v in results.values()) else 1)
