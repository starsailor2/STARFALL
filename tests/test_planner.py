"""Thinking through longer requests: the notebook, plan repair, the reading answer and the loop guard."""
from pathlib import Path
import sys
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'desktop'))
from intent import parse
from planner import (LoopGuard, add_finding, compose_request, notebook, parse_replan, replan_request, same_line)


class Notebook(unittest.TestCase):
    def test_keeps_summaries_and_notes_not_errors(self):
        plan = {}
        add_finding(plan, 'Open Amazon', 'done', 'verified complete by step_done (p=0.91) without another planner turn')
        add_finding(plan, 'Note the price on Amazon', 'done', 'iPhone 16 is ₹69,900', ['iPhone 16 128 GB: ₹69,900', 'iPhone 16 128 GB: ₹69,900'])
        add_finding(plan, 'Open Flipkart', 'error', 'the planner returned no text', ['Flipkart shows a login pop-up'])
        self.assertEqual(len(plan['findings']), 2)  # the empty engine summary leaves nothing to keep
        self.assertEqual(plan['findings'][0]['notes'], ['iPhone 16 128 GB: ₹69,900'])
        self.assertEqual(plan['findings'][1], {'step': 'Open Flipkart', 'status': 'error', 'summary': '',
                                               'notes': ['Flipkart shows a login pop-up']})
        text = notebook(plan['findings'])
        self.assertIn('- Note the price on Amazon: iPhone 16 is ₹69,900 Notes: iPhone 16 128 GB: ₹69,900', text)
        self.assertIn('- Open Flipkart [error]: Notes: Flipkart shows a login pop-up', text)

    def test_bounded_newest_kept(self):
        plan = {}
        for i in range(30):add_finding(plan, f'Step {i}', 'done', 'x' * 300)
        text = notebook(plan['findings'], 2500)
        self.assertLessEqual(len(text), 2500)
        self.assertIn('Step 29', text)
        self.assertNotIn('Step 0:', text)


class Replan(unittest.TestCase):
    plan = {'goal': 'compare iPhone 16 on Amazon and Flipkart', 'depth': 'deep', 'index': 1,
            'steps': ['Open Amazon', 'Search Amazon for iPhone 16', 'Note the price'],
            'findings': [{'step': 'Open Amazon', 'status': 'done', 'summary': 'Amazon is open', 'notes': []}]}

    def test_request_names_goal_done_failed_and_findings(self):
        text = replan_request(self.plan, 'No search box found')
        for part in ('Goal: "compare iPhone 16', 'Steps done: 1. Open Amazon', 'Amazon is open',
                     'Failed step 2: "Search Amazon for iPhone 16"', 'Why it failed: No search box found',
                     'planned after it: 3. Note the price', 'At most 10 steps'):
            self.assertIn(part, text)

    def test_parse(self):
        self.assertEqual(parse_replan('```json\n{"steps": ["Open amazon.in/s?k=iphone+16", " "]}\n```'),
                         {'steps': ['Open amazon.in/s?k=iphone+16']})
        self.assertEqual(parse_replan('{"give_up": "Amazon wants you to sign in."}'), {'give_up': 'Amazon wants you to sign in.'})
        self.assertEqual(len(parse_replan('{"steps": [%s]}' % ','.join(f'"s{i}"' for i in range(20)), 6)['steps']), 6)
        self.assertIn('give_up', parse_replan('{"steps": []}'))
        with self.assertRaises(ValueError):parse_replan('I think you should try again')


class Compose(unittest.TestCase):
    def test_answer_request_carries_the_notes_and_what_failed(self):
        plan = {'goal': 'compare prices', 'findings': [{'step': 'Note Amazon price', 'status': 'done', 'summary': '',
                                                        'notes': ['₹69,900']}]}
        text = compose_request(plan, ('Note Flipkart price', 'Flipkart wants a sign-in'))
        self.assertIn('My request: "compare prices"', text)
        self.assertIn('₹69,900', text)
        self.assertIn('could not finish "Note Flipkart price": Flipkart wants a sign-in', text)


class Intent(unittest.TestCase):
    def test_step_limits_follow_depth_and_report_only_for_act(self):
        steps = '[' + ','.join(f'"s{i}"' for i in range(12)) + ']'
        fast = parse('{"for_me": true, "kind": "act", "steps": %s, "depth": "fast", "report": true}' % steps)
        deep = parse('{"for_me": true, "kind": "act", "steps": %s, "depth": "deep"}' % steps)
        self.assertEqual((len(fast['steps']), fast['report']), (6, True))
        self.assertEqual((len(deep['steps']), deep['report']), (10, False))
        self.assertFalse(parse('{"for_me": true, "kind": "answer", "report": true}')['report'])

    def test_replan_goes_through_the_same_model_path_as_intent(self):
        try:from freefall.providers.fake import FakeProvider
        except ImportError:self.skipTest('needs the engine Python')
        import asyncio
        from intent import replan
        model = FakeProvider('x', script='Sure.\n{"steps": ["Open amazon.in/s?k=iphone+16", "Note the first price"]}')
        self.assertEqual(asyncio.run(replan(model, 'Goal: …', limit=1)), {'steps': ['Open amazon.in/s?k=iphone+16']})
        self.assertIn('repair a step plan', model.calls[0]['messages'][0].content)


class Loops(unittest.TestCase):
    def test_same_line_tolerates_pointer_jitter_only(self):
        self.assertTrue(same_line('click 640 400', 'click 646 395'))
        self.assertFalse(same_line('click 640 400', 'click 640 460'))
        self.assertFalse(same_line('type "iphone 16"', 'type "iphone 17"'))
        self.assertTrue(same_line('press  Control+L', 'press control+l'))

    def test_near_repeats_without_change_warn_then_stop(self):
        guard = LoopGuard()
        self.assertIsNone(guard.after_turn(['click 640 400'], False))
        self.assertIsNone(guard.after_turn(['click 642 401'], False))
        self.assertIsNone(guard.after_turn([], False))  # looking only: neither loops nor resets
        self.assertEqual(guard.after_turn(['click 638 399'], False)[0], 'warn')
        self.assertEqual(guard.after_turn(['click 640 400'], False)[0], 'stop')

    def test_repeats_that_change_the_screen_are_progress(self):
        guard = LoopGuard()
        for _ in range(6):self.assertIsNone(guard.after_turn(['scroll 640 400 0 600'], True))

    def test_ping_pong(self):
        guard = LoopGuard()
        a, b = ['click 100 200'], ['press alt+left']
        self.assertIsNone(guard.after_turn(a, True))
        self.assertIsNone(guard.after_turn(b, True))
        self.assertIsNone(guard.after_turn(a, True))
        verdict = guard.after_turn(b, True)
        self.assertEqual(verdict[0], 'warn'); self.assertIn('back and forth', verdict[1])
        self.assertIsNone(guard.after_turn(['click 400 500'], True))  # it listened: something else
        self.assertIsNone(guard.after_turn(['type "hello"'], True))


class WorkerLoop(unittest.TestCase):
    """The real desktop worker in Dry-run (no input is sent) with a scripted model that goes back and forth."""
    def test_ping_pong_is_told_once_then_ends_the_step_with_its_notes(self):
        import json, os, subprocess, tempfile
        root = Path(__file__).resolve().parents[1]
        turns = ['note "Amazon price: Rs 69,900"\nclick 100 200', 'click 300 400', 'click 100 200', 'click 300 400',
                 'click 100 200', 'done "should not get here"']
        with tempfile.TemporaryDirectory() as folder:
            script = Path(folder) / 'plan.txt'; script.write_text('\n---\n'.join(turns) + '\n', encoding='utf-8')
            env = {**os.environ, 'FREEFALL_FAKE_SCRIPT_FILE': str(script)}
            proc = subprocess.Popen([sys.executable, '-I', '-B', str(root / 'desktop/worker.py'), '--desktop-server'],
                                    stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                                    encoding='utf-8', env=env, creationflags=subprocess.CREATE_NO_WINDOW)
            for message in ({'type': 'start', 'screen': True, 'provider': 'fake:scripted'},
                            {'type': 'run', 'req': 't1', 'text': 'note the price', 'mode': 'dry-run',
                             'provider': 'fake:scripted', 'providers': ['fake:scripted']}):
                proc.stdin.write(json.dumps(message) + '\n'); proc.stdin.flush()
            rows = []
            for line in proc.stdout:
                if line.startswith('{'):rows.append(json.loads(line))
                if rows and rows[-1]['type'] == 'result':break
            proc.stdin.write(json.dumps({'type': 'shutdown'}) + '\n'); proc.stdin.flush()
            proc.stdin.close(); proc.wait(30); proc.stdout.close(); proc.stderr.close()
        result = rows[-1]
        logs = [r['message'] for r in rows if r['type'] == 'log']
        self.assertEqual(result['status'], 'stuck', rows[-6:])
        self.assertIn('Going round in circles: going back and forth', result['error'])
        self.assertEqual(result['notes'], ['Amazon price: Rs 69,900'])
        self.assertEqual([m.split(',')[0] for m in logs if m.startswith('loop guard')], ['loop guard: warn', 'loop guard: stop'])


if __name__ == '__main__':
    unittest.main()
