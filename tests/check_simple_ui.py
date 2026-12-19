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
    heard = []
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
        # 5c. a multi-step request runs as steps, each knowing the goal; a failed step stops the rest
        ui.on_words('search for MrBeast on YouTube and open his channel', .95, 'neural')
        intent = [m for m in chat if m.get('type') == 'intent'][-1]
        steps = ['Open YouTube', 'Click YouTube\'s search box, type MrBeast and press Enter', 'Click the MrBeast channel in the results']
        ui.handle({'type': 'intent', 'req': intent['req'], 'for_me': True, 'route': 'act', 'request': 'search MrBeast on YouTube and open his channel',
                   'steps': steps, 'timing': 'now'})
        first = desktop[-1]
        check('plan_step_1', first.get('text') == 'Open YouTube' and first.get('step') == 1 and first.get('steps') == steps
              and 'Step 1/3' in ui.hud.caption_text, (first, ui.hud.caption_text))
        check('step_shown_under_the_star', ui.hud.step == '1/3', ui.hud.step)
        ui.handle({'type': 'result', '_run_id': ui.run_id, 'status': 'done', 'summary': 'YouTube is open'})
        ui.handle({'type': 'exited', '_run_id': ui.run_id}); pump(ui, lambda: desktop[-1].get('step') == 2, 1)
        check('plan_step_2', desktop[-1].get('step') == 2 and 'search box' in desktop[-1].get('text', ''), desktop[-1])
        runs_before = len(desktop)
        ui.handle({'type': 'result', '_run_id': ui.run_id, 'status': 'error', 'summary': 'the planner returned no text'})
        ui.handle({'type': 'exited', '_run_id': ui.run_id}); pump(ui, lambda: len(desktop) > runs_before, 1)
        check('failed_step_is_retried_once', len(desktop) > runs_before and desktop[-1].get('step') == 2 and ui.plan, desktop[-1])
        ui.handle({'type': 'result', '_run_id': ui.run_id, 'status': 'error', 'summary': 'No search box found'})
        ui.handle({'type': 'exited', '_run_id': ui.run_id}); pump(ui, lambda: False, .3)
        check('failed_step_stops_the_plan', ui.plan is None and desktop[-1].get('step') == 2 and 'Stopped at step 2/3' in ui.hud.caption_text,
              ui.hud.caption_text)
        # 5d. an answer that is really an action becomes a task: no "modes"
        ui.session_submit('what is this page about', 'answer')
        ui.handle({'type': 'chat_partial', '_run_id': ui.run_id, 'text': 'ACT: Click the Subscribe button'})
        ui.handle({'type': 'result', '_run_id': ui.run_id, 'status': 'done', 'summary': 'ACT: Click the Subscribe button'})
        pump(ui, lambda: desktop[-1].get('text') == 'Click the Subscribe button', 1)
        check('answer_hands_over_actions', desktop[-1].get('text') == 'Click the Subscribe button' and desktop[-1].get('mode') == 'drive'
              and 'ACT' not in ui.hud.card_text, desktop[-1])
        ui.handle({'type': 'exited', '_run_id': ui.run_id}); ui.root.update()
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
    finally:
        try:ui.quit()
        except Exception as exc:results['quit'] = f'FAILED {exc}'
models.usable = real_usable
for name, state in results.items():print(f'{state:>8}  {name}')
sys.exit(0 if all(v == 'passed' for v in results.values()) else 1)
