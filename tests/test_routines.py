from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'desktop'))
from routines import DAY, Routines, chrome_tabs, launch_tab, memory_command, spoken_trigger
from hearing import Hearing
from progress import checklist


class ChecklistTests(unittest.TestCase):
    def test_current_step_always_visible(self):
        for size in range(2, 9):
            steps = [f'Action {i}' for i in range(size)]
            for index in range(size):
                rows = checklist(dict(steps=steps, index=index))
                self.assertLessEqual(len(rows), 6)
                self.assertEqual([text for state, text in rows if state == 'current'], [steps[index]])
                self.assertLessEqual(sum(state != 'more' for state, _ in rows), 4)

    def test_unverified_is_not_a_checkmark(self):
        plan = dict(steps=['Open Chrome', 'Search', 'Read results'], index=1, unverified={0})
        self.assertEqual(checklist(plan), [('uncertain', 'Open Chrome'), ('current', 'Search'),
                                           ('pending', 'Read results')])


class MemoryTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / 'routines.json'
        self.now = 100 * DAY
        self.store = Routines(self.path, lambda: self.now)

    def test_explicit_phrases(self):
        self.assertEqual(memory_command('Remember that as Morning.'), ('save', 'Morning'))
        self.assertEqual(memory_command('Run routine Morning!'), ('run', 'Morning'))
        self.assertIsNone(memory_command('Could you run routine Morning?'))
        self.assertIsNone(memory_command('remember to buy apples'))

    def test_shortcuts_are_explicit_and_limited_to_known_tabs(self):
        steps = ['Open Gmail in Chrome', 'Open WhatsApp Web in Google Chrome']
        self.store.save('Wake up', steps)
        self.assertEqual(self.store.shortcuts(), [])
        self.store.save('Wake up', steps, 'wake up', shortcut=True)
        self.assertEqual(Routines(self.path).shortcuts(), ['wake up'])
        self.assertEqual(chrome_tabs(steps), ['https://mail.google.com', 'https://web.whatsapp.com'])
        for name, cmds in [('Stop listening', steps), ('Test', steps + ['type hi']),
                           ('Test', ['Open https://example.org in Chrome'])]:
            with self.assertRaises(ValueError):self.store.save(name, cmds, shortcut=True)
        with self.assertRaises(ValueError):launch_tab('--profile-directory=anything')
        self.assertEqual(spoken_trigger('Hey Star Fall, Wake up!', self.store.shortcuts()), 'wake up')

    @patch('hearing.emit')
    def test_idle_recognizer_emits_only_the_saved_name_or_pause(self, emit):
        worker = Hearing.__new__(Hearing)
        worker.voiceprint = None
        worker.idle_names, worker.listen_id = ['wake up'], 'idle1'
        worker.recognizer = Mock()
        result = worker.recognizer.create_stream.return_value.result
        for result.text in ['Wake up', 'Starfall, wake', 'When I say Starfall, wake up',
                            'Starfall, wake up later', 'Starfall, open Gmail', 'Freefall, wake up']:
            worker.transcribe([])
        emit.assert_not_called()
        result.text = 'Starfall, wake up.'
        worker.transcribe([])
        emit.assert_called_once_with('shortcut', key='wake up', listen_id='idle1')
        result.text = 'Starfall, stop listening.'
        worker.transcribe([])
        emit.assert_called_with('pause_idle', listen_id='idle1')

    def test_local_reload_rename_keep_forget(self):
        self.store.save('Morning', ['open Chrome', 'new tab'])
        self.assertEqual(Routines(self.path).items, self.store.items)
        with self.assertRaises(ValueError):self.store.save('morning', ['open other'])
        self.store.save('Day', ['open Chrome'], 'morning')
        self.assertNotIn('morning', self.store.items)
        self.now += 30*DAY
        self.assertIn('Keep or forget', self.store.reminder())
        self.assertFalse(Routines(self.path, lambda: self.now).reminder())
        self.now += 7*DAY
        self.assertTrue(self.store.reminder())
        self.store.update('day', 'keep')
        self.assertFalse(self.store.stale())
        self.now += 30*DAY
        self.assertEqual(self.store.stale(), ['day'])
        self.store.update('day', 'used')
        self.assertFalse(self.store.stale())
        self.assertEqual(self.store.items['day']['runs'], 1)
        self.store.update('day', 'forget')
        self.assertFalse(Routines(self.path).items)
        self.assertNotIn('Chrome', self.path.read_text())

    def test_write_failure_does_not_apply_edits(self):
        self.store.save('Daily', ['open Chrome'])
        with patch('routines.os.replace', side_effect=OSError):
            with self.assertRaises(OSError):self.store.update('daily', 'forget')
        self.assertEqual(self.store.items, Routines(self.path).items)
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])

    def test_reject_invalid_content_and_retain_bad_file(self):
        for steps in [[], [''], ['a\nb'], ['type password'], ['open browser'] * 9]:
            with self.assertRaises(ValueError):self.store.save('Office', steps)
        self.path.write_text('broken')
        with self.assertRaises(ValueError):Routines(self.path).save('Office', ['Open Chrome'])
        self.assertEqual(self.path.read_text(), 'broken')


if __name__ == "__main__":
    unittest.main()
