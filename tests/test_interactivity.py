"""Voice shortcuts, wake-word tolerance, instant commands and friendly errors."""
from pathlib import Path
import sys
import unittest
from types import SimpleNamespace
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'desktop')]
from live_voice import chat_command, live_intent, normalized
from quick_commands import quick_plan
from conversation import friendly_error
from browser_controls import resolve_request
from session_router import browser_request


class NamedClick(unittest.TestCase):
    def test_only_one_enabled_button_with_that_label(self):
        page = SimpleNamespace(elements={1:dict(role='AXButton', title='Gray'),
                                         2:dict(role='AXButton', title='Blue'),
                                         3:dict(role='AXLink', title='Blue')})
        request = browser_request('Click on the blue button.')
        self.assertEqual(resolve_request(request, page), 'press #2')
        with self.assertRaises(ValueError):resolve_request(browser_request('Click the green button'), page)
        page.elements[2]['enabled'] = False
        with self.assertRaises(ValueError):resolve_request(request, page)
        page.elements[2]['enabled'] = True
        page.elements[4] = page.elements[2].copy()
        with self.assertRaises(ValueError):resolve_request(request, page)


class WakeWord(unittest.TestCase):
    def test_dictation_variants_count_as_the_wake_word(self):
        # Exactly what Windows dictation produced for "Starfall, ..." in the matrix test.
        for heard in ('Starr fall open downloads','Starr Faulk what time is it','Star fall open downloads',
                      'Starfall open Downloads','Hey Starfall open Downloads','Free fall open downloads',
                      'Hey start boy, open downloads','Starboy open downloads','Stafford open downloads'):
            action,request=live_intent(heard,.9)
            self.assertEqual(action,'request',heard)
            self.assertNotRegex(request.lower(),r'^(star|free)',heard)

    def test_unrelated_words_are_not_wake_words(self):
        self.assertEqual(live_intent('staff of the meeting ran late',.9)[0],'ignore')
        self.assertEqual(normalized('Starling falls'),'starling falls')

    def test_approval_still_requires_the_wake_word(self):
        # The command grammar now recognizes "confirm action" without the wake word.
        self.assertEqual(live_intent('confirm action',.95,'',True)[0],'ignore')
        self.assertEqual(live_intent('Starfall confirm action',.95,'',True)[0],'approve')


class VoiceShortcuts(unittest.TestCase):
    def test_local_shortcuts(self):
        self.assertEqual(chat_command('new conversation'),'new_chat')
        self.assertEqual(chat_command('Starfall, read that again'),'read_again')
        self.assertEqual(chat_command('Starr fall copy that'),'copy_answer')
        self.assertEqual(chat_command("What's on my screen?"),'ask_screen')
        self.assertEqual(chat_command('stop talking'),'quiet')
        self.assertIsNone(chat_command('copy that file to my desktop'))
        self.assertIsNone(chat_command('what is on my screen right now in the corner'))


class InstantComputerCommands(unittest.TestCase):
    def test_new_local_chords(self):
        expected={'scroll to the bottom':'control+end','Scroll to the top.':'control+home',
                  'minimize window':'cmd+down','maximize this window':'cmd+up','show desktop':'cmd+d',
                  'switch to the next window':'alt+tab','copy that':'control+c','paste':'control+v',
                  'please select all':'control+a','redo':'control+y'}
        for phrase,chord in expected.items():
            self.assertEqual(quick_plan(phrase),(['press '+chord],False),phrase)

    def test_only_exact_phrases(self):
        self.assertEqual(quick_plan('copy that paragraph and paste it into Word'),(None,False))
        self.assertEqual(quick_plan('minimize window and open Chrome'),(None,False))
        # Close approval semantics are unchanged.
        self.assertEqual(quick_plan('please close this tab'),(['press control+w'],True))


class Errors(unittest.TestCase):
    def test_usage_limit_is_explained(self):
        raw=('Codex error: You\u2019ve hit your usage limit. Upgrade to Pro (https://chatgpt.com/explore/pro), '
             'visit https://chatgpt.com/settings/usage to purchase more credits or try again at 5:16 PM.')
        text=friendly_error(raw)
        self.assertIn('until 5:16 PM',text)
        self.assertIn('Instant voice commands',text)
        self.assertEqual(friendly_error('something else'),'something else')


if __name__=='__main__':unittest.main(verbosity=2)
