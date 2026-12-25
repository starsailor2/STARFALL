"""Live teaching, named recall, stale review and interruption. No microphone or desktop input."""
from pathlib import Path
import ctypes
import queue
import sys
import tempfile
import time
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'desktop'))
from starfall import Starfall
from routines import DAY, Routines


class Face:
    events = queue.Queue()
    updates = []
    def send(self, msg):
        if msg.get('rows'):
            self.rows = msg['rows']
            self.updates.append(self.rows)
        return True


ctypes.windll.shcore.SetProcessDpiAwareness(1)
with tempfile.TemporaryDirectory(dir=ROOT/'state') as tmp:
    ui = Starfall(Path(tmp)/'settings.json', Face())
    errors = []
    ui.root.report_callback_exception = lambda kind, exc, tb: errors.append(exc)
    ui.ensure_chat_worker = ui.ensure_desktop_worker = ui.ensure_hearing = lambda: True
    sent = []
    ui.write = lambda proc, msg: True
    ui.chat_send = lambda msg: False
    ui.desktop_send = lambda msg: sent.append(msg) or True
    ui.settings.update(all_allowed=True)
    ui.track_focus = lambda: None
    ui.last_target = 0
    ui.fast_model = lambda: 'chatgpt:default'

    def say(text):
        ui.on_words(text, .97, 'neural')

    def finish(status):
        rid = ui.run_id
        ui.handle(dict(type='result', _run_id=rid, status=status, summary=status))
        ui.handle(dict(type='exited', _run_id=rid))
        time.sleep(.09); ui.root.update()

    try:
        ui.start_session()
        ui.schedule_next(('Open Chrome', 'act', None, None))
        say('stop')
        time.sleep(.08); ui.root.update()
        assert not ui.busy and not ui.next_timer
        steps = ['Open Chrome', 'New tab']
        ui.session_submit('Open Chrome and start a tab', 'act', steps=steps)
        assert ui.face.rows == [('current', 'Open Chrome'), ('pending', 'New tab')]
        finish('done')
        assert ui.face.rows == [('done', 'Open Chrome'), ('current', 'New tab')]
        finish('done')
        say('Starfall, remember that as Morning.')
        assert ui.hud.approval and not ui.routines.items
        say('yes')
        assert not ui.routines.items and ui.hud.approval
        ui.hud.answer_approval(True)
        assert ui.routines.items['morning']['steps'] == steps
        ui.end_session()
        assert not ui.teachable
        ui.routines = Routines(ui.routines.path)
        ui.start_session()
        say('run routine morning')
        say('Starfall, run routine mornings')
        assert not ui.busy
        say('Starfall, run routine morning')
        assert sent[-1]['text'] == steps[0]
        finish('unverified')
        assert not ui.busy and not ui.plan and ui.routines.items['morning']['runs'] == 0
        say('Starfall, run routine morning')
        finish('done')
        assert sent[-1]['text'] == steps[1]
        finish('done')
        assert ui.routines.items['morning']['runs'] == 1
        say('Starfall, run routine morning')
        ui.end_session()
        finish('done')
        assert not ui.busy and ui.routines.items['morning']['runs'] == 1
        assert not (Path(tmp)/'session-log.jsonl').exists()
        ui.routines.clock = lambda: time.time()+31*DAY
        ui.start_session()
        assert 'Keep or forget' in ui.hud.card_text
        say('Starfall, review memory')
        ui.root.update()
        panel = ui.memory_panel
        assert not ui.session and panel.keep.winfo_ismapped()
        panel.keep.invoke(); ui.root.update()
        assert not panel.keep.winfo_ismapped()
        panel.edit_selected(); ui.root.update()
        assert panel.steps.get('1.0','end-1c').splitlines() == steps
        panel.browse(); ui.root.update()
        with patch('tkinter.messagebox.askyesno', return_value=False):panel.change('forget')
        assert ui.routines.items
        with patch('tkinter.messagebox.askyesno', return_value=True):panel.change('forget')
        ui.root.update()
        assert not ui.routines.items
        panel.edit()
        panel.name.insert(0, 'Wake up')
        sites = ['LinkedIn', 'Gmail', 'WhatsApp Web', 'YouTube']
        steps = [f'Open {site} in Chrome' for site in sites]
        panel.steps.insert('1.0', '\n'.join(steps))
        panel.shortcut.set(True)
        ui.root.update()
        panel.event_generate('<Control-s>')
        ui.root.update()
        assert ui.routines.shortcuts() == ['wake up']
        panel.destroy()
        ui.root.update()
        heard = []
        ui.write = lambda proc, msg: heard.append(msg) or True
        ui.handle(dict(type='ready'))
        assert not ui.speech
        ui.handle(dict(type='face_menu', item='standby'))
        token = ui.listen_id
        assert token and heard[-1]['idle_names'] == ['wake up']
        assert ui.star_state == 'idle'
        ui.handle(dict(type='listening', listen_id=token))
        assert ui.star_state == 'standby'
        sent.clear()
        ui.face.updates.clear()
        trigger = dict(type='shortcut', key='wake up', listen_id=token)
        with patch('starfall.launch_tab') as launch:
            launch.return_value.poll.return_value = 0
            ui.handle(dict(trigger, listen_id='stale'))
            assert not launch.called
            ui.handle(trigger)
            ui.handle(trigger)
            assert ui.glow.on and ui.busy and not ui.session and not ui.takeover
            deadline = time.monotonic() + 6
            while ui.busy and time.monotonic() < deadline:
                ui.root.update()
                time.sleep(.01)
            assert not ui.busy and not ui.glow.on and not sent
            assert ui.routines.items['wake up']['runs'] == 1
            assert [row for rows in ui.face.updates for state, row in rows if state == 'current'] == steps
            ui.handle(trigger)
            assert [call.args[0] for call in launch.call_args_list] == [
                'https://www.linkedin.com', 'https://mail.google.com',
                'https://web.whatsapp.com', 'https://www.youtube.com']
            ui.start_session()
            assert heard[-2]['type'] == 'pause' and 'idle_names' not in heard[-1]
            ui.handle(trigger)
            ui.last_shortcut = ('', 0)
            say('Starfall, wake up')
            assert launch.call_count == 5
            ui.end_session()
            assert ui.listen_id != token and heard[-1]['idle_names'] == ['wake up']
            ui.handle(dict(type='pause_idle', listen_id=ui.listen_id))
            assert not ui.speech and not ui.settings['idle_listening'] and ui.star_state == 'idle'
            time.sleep(.5); ui.root.update()
            assert launch.call_count == 5
        assert not errors, errors
        print('Passed teaching, approval, reload, replay, review, deletion, idle and Live shortcuts, cancellation and cooldown.')
    finally:
        ui.quit()
