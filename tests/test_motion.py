"""The motion layer: screenshot pixels -> screen pixels, what an aim is called, secrets kept off screen, drawings
for the face, where answers go; and a dry run of the real desktop worker (nothing is posted: the pointer is a
recording) that must say glide/aim/act/typing/pilot_end in order, in screen pixels."""
import asyncio
import os
from pathlib import Path
import sys
import tempfile
import unittest
ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'desktop')]
import motion as m

# A 2560x1440 monitor left of the main one (x from -2560), captured at 1280x720: 2 screen px per shot px.
LEFT = {'x': -2560, 'y': 0, 'width_pt': 2560, 'height_pt': 1440}


class Conversions(unittest.TestCase):
    def test_points_and_rects_land_on_the_right_monitor(self):
        self.assertEqual(m.to_screen(640, 360, 1280, 720, LEFT), [-1280, 720])
        self.assertEqual(m.rect_to_screen(10, 20, 100, 40, 1280, 720, LEFT), [-2540, 40, -2340, 120])
        self.assertEqual(m.to_screen(5, 5, 1280, 720, None), [5, 5])  # no display: shot pixels are screen pixels
        self.assertEqual(m.centre([0, 0, 101, 51]), [50, 26])

    def test_drawings_become_screen_pixels_with_options_on_top(self):
        box = m.draw_message({'verb': 'box', 'args': {'x': 10, 'y': 20, 'w': 100, 'h': 40, 'id': 'b1', 'keep': True,
                                                      'color': 'red', 'width': 3, 'label': 'Price'},
                              'width': 1280, 'height': 720, 'display': LEFT})
        self.assertEqual(box, {'type': 'draw', 'verb': 'box', 'id': 'b1', 'keep': True, 'color': 'red',
                               'args': {'x': -2540, 'y': 40, 'w': 200, 'h': 80, 'width': 6.0, 'label': 'Price'}})
        arrow = m.draw_message({'verb': 'arrow', 'args': {'x1': 0, 'y1': 0, 'x2': 10, 'y2': 10}, 'width': 1280,
                                'height': 720, 'display': LEFT})['args']
        self.assertEqual(arrow, {'x1': -2560, 'y1': 0, 'x2': -2540, 'y2': 20})
        circle = m.draw_message({'verb': 'circle', 'args': {'x': 1, 'y': 1, 'r': 30}, 'width': 1280, 'height': 720,
                                 'display': LEFT})['args']
        self.assertEqual(circle['r'], 60)
        ink = m.draw_message({'verb': 'pen', 'args': {'x': 0, 'y': 0, 'moves': [[5, 5]], 'speed': 700},
                              'width': 1280, 'height': 720, 'display': LEFT})['args']
        self.assertEqual((ink['moves'], ink['speed']), ([[10, 10]], 1400))  # moves stay relative, scaled
        stroke = m.draw_message({'verb': 'stroke', 'args': {'pts': [[0, 0], [10, 5]]}, 'width': 1280, 'height': 720,
                                 'display': LEFT})['args']
        self.assertEqual(stroke['pts'], [[-2560, 0], [-2540, 10]])
        self.assertEqual(m.draw_message({'verb': 'clear', 'args': {}})['verb'], 'clear')

    def test_element_drawings_use_the_element_frame(self):
        el = {'x': 100, 'y': 50, 'w': 40, 'h': 20, 'title': 'Buy'}
        self.assertEqual(m.element_shape('el_box', {'element': el, 'el': 3, 'table': 't', 'label': 'here'}),
                         ('box', {'x': 100, 'y': 50, 'w': 40, 'h': 20, 'label': 'here'}))
        self.assertEqual(m.element_shape('el_point', {'element': el, 'label': 'Buy'}), ('point', {'x': 120, 'y': 60, 'label': 'Buy'}))
        self.assertIsNone(m.element_shape('el_box', {'element': {}}))


class Labels(unittest.TestCase):
    CONTROLS = [{'name': 'Toolbar', 'rect': [0, 0, 1000, 100]},
                {'name': 'Search', 'rect': [100, 20, 400, 60]},
                {'name': 'Go', 'rect': [410, 20, 450, 60]},
                {'name': '', 'rect': [0, 0, 5000, 5000]},
                {'name': 'Password', 'rect': [100, 200, 400, 240], 'password': True}]

    def test_the_smallest_named_control_under_the_point(self):
        self.assertEqual(m.control_at(self.CONTROLS, 200, 40)['name'], 'Search')
        self.assertEqual(m.control_at(self.CONTROLS, 600, 50)['name'], 'Toolbar')

    def test_else_the_nearest_within_reach(self):
        self.assertEqual(m.control_at(self.CONTROLS[1:], 430, 80)['name'], 'Go')  # 20 px from Go, 36 from Search
        self.assertIsNone(m.control_at(self.CONTROLS, 2000, 2000))

    def test_labels_are_short_names_or_the_action(self):
        self.assertEqual(m.aim_label(None, m.PLAIN['right']), 'Right-click')
        self.assertEqual(m.aim_label({'name': 'x' * 80}), 'x' * 39 + '\u2026')
        self.assertEqual(m.aim_label({'name': 'Sign-in code', 'password': True}), 'Sign-in code (password)')
        self.assertEqual(m.key_label(('control', 't')), 'Ctrl+T')
        self.assertEqual(m.key_label(('return',)), 'Enter')
        self.assertEqual(m.key_label(('cmd',)), 'Win')
        self.assertEqual(m.key_label(('option', 'f4')), 'Alt+F4')
        self.assertEqual(m.scroll_label(300), 'Scroll down')

    def test_secrets_never_show(self):
        for name in ('Password', 'Enter your passcode', 'PIN', 'One-time code', 'CVV'):
            self.assertTrue(m.is_secret(name), name)
        self.assertFalse(m.is_secret('Search', 'Spinach'))
        self.assertEqual(m.typing_text('hunter2', secret=True), '•••')
        self.assertEqual(m.typing_text('a  b\nc'), 'a b c')


class Answers(unittest.TestCase):
    def test_short_captions_stay_in_the_note(self):
        self.assertFalse(m.wants_card('Opened YouTube'))
        self.assertFalse(m.wants_card(''))

    def test_longer_answers_and_tables_become_cards(self):
        self.assertTrue(m.wants_card('word ' * 40))
        self.assertTrue(m.wants_card('Flipkart is cheaper.\n\n| Store | Price |\n|---|---|\n| Amazon | 1 |'))
        self.assertTrue(m.wants_card('a\nb\nc'))


class DryRunWorker(unittest.TestCase):
    """The real worker's run_task in dry run, its pointer a recording that follows the posted moves."""

    def test_event_order_and_screen_coordinates(self):
        import freefall.act.backend as backend
        from freefall.act.mapping import Mapping
        from freefall.act.quartz import DryRunBackend
        from freefall.capture.displays import pick_display
        import worker

        class Pointer(worker.GlidingBackend):
            here = (5.0, 5.0)
            def cursor(self):return round(self.here[0]), round(self.here[1])

        class Recorder(DryRunBackend):
            def post(self, e):
                super().post(e)
                if e.x is not None:Pointer.here = (e.x, e.y)

        made = []
        real = backend.make_input_backend
        backend.make_input_backend = lambda live: made.append(Pointer(Recorder())) or made[-1]
        events = []
        with tempfile.TemporaryDirectory() as folder:
            script = Path(folder) / 'plan.txt'
            script.write_text('click 640 360\ntype "hello"\npress return\nanswer 100 50 "It is here"\n'
                              'box 10 20 100 40\ndone "ok"\n', encoding='utf-8')
            os.environ['FREEFALL_FAKE_SCRIPT_FILE'] = str(script)
            try:
                asyncio.run(worker.run_task({'text': 'motion layer self test', 'mode': 'dry-run',
                                             'provider': 'fake:scripted', 'providers': ['fake:scripted']},
                                            emit=lambda kind, **data: events.append({'type': kind, **data})))
            finally:
                backend.make_input_backend = real
                os.environ.pop('FREEFALL_FAKE_SCRIPT_FILE', None)
        self.assertTrue(made and not any(e.kind not in ('mouse_move', 'mouse_down', 'mouse_up', 'key_down', 'key_up',
                                                          'unicode') for e in made[0].inner.posted))
        kinds = [e['type'] for e in events if e['type'] in m.MOTION]
        self.assertEqual(kinds, ['aim', 'glide', 'act', 'aim', 'typing', 'act', 'aim', 'act', 'pilot_end'], events)
        status = next(e for e in events if e['type'] == 'status')
        width, height = status['screen']
        frame = type('F', (), {'width': width, 'height': height, 'display': pick_display(0)})()
        expected = [round(v) for v in Mapping.for_frame(frame).to_global(640, 360)]
        motion = [e for e in events if e['type'] in m.MOTION]
        aim, glide, act = motion[0], motion[1], motion[2]
        self.assertEqual((aim['at'], aim['verb'], aim['label']), (expected, 'click', 'Click'))
        self.assertEqual(glide['to'], expected)
        self.assertTrue(200 <= glide['ms'] <= 450)
        self.assertEqual(act, {'type': 'act', 'verb': 'click', 'at': expected})
        self.assertEqual((motion[3]['verb'], motion[3]['label'], motion[3]['at']), ('type', 'Typing', expected))
        self.assertEqual(motion[4], {'type': 'typing', 'text': 'hello'})
        self.assertEqual((motion[6]['verb'], motion[6]['label']), ('press', 'Enter'))
        say = next(e for e in events if e['type'] == 'say')
        self.assertEqual(say['at'], [round(v) for v in Mapping.for_frame(frame).to_global(100, 50)])
        self.assertTrue(any(e['type'] == 'drawing' and e['verb'] == 'box' for e in events))
        self.assertLess(events.index(motion[-1]), len(events))  # pilot_end is sent even after the result


if __name__ == '__main__':unittest.main(verbosity=2)
