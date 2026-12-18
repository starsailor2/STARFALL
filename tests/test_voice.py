"""Voice phrases: stop, approvals by voice (wake word required), echo guards, exact close commands."""
from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'desktop'))
from live_voice import live_intent
from quick_commands import quick_plan


class LiveVoiceTests(unittest.TestCase):
    def test_local_commands_and_stop(self):
        self.assertEqual(live_intent('Freefall, type microphone test'),('request','type microphone test'))
        self.assertEqual(live_intent('Freefall stop')[0],'stop')
        self.assertEqual(live_intent('Stop listening')[0],'live_off')
        self.assertEqual(live_intent('we had a nice lunch')[0],'ignore')

    def test_echo_cannot_start_tasks_or_approve_actions(self):
        spoken='Freefall confirm action'
        self.assertEqual(live_intent(spoken,.9,spoken,True)[0],'ignore')
        self.assertEqual(live_intent('Open Notepad',.9,'I will open Notepad now')[0],'ignore')
        self.assertEqual(live_intent('Freefall confirm action',.9,'',True)[0],'approve')
        self.assertEqual(live_intent('Freefall confirm action',.4,'',True)[0],'ignore')
        self.assertEqual(live_intent('confirm action',.9,'',True)[0],'ignore')
        self.assertEqual(live_intent('Freefall cancel action',.4,'',True)[0],'deny')

    def test_low_confidence_is_reviewed(self):
        self.assertEqual(live_intent('open Notepad',.2)[0],'review')

    def test_spoken_replies_cannot_trigger_unaddressed_commands(self):
        self.assertEqual(live_intent('zoom in',.9,'Unrelated spoken reply',speaking=True)[0],'ignore')
        self.assertEqual(live_intent('Starfall zoom in',.9,'Unrelated spoken reply',speaking=True)[0],'request')
        self.assertEqual(live_intent('Starfall confirm action',.9,'Unrelated spoken reply',True,True)[0],'ignore')

    def test_wake_word_variant_from_windows_dictation(self):
        self.assertEqual(live_intent('Free fall, type microphone test'),('request','type microphone test'))


class InputGuards(unittest.TestCase):
    def test_close_approval_only_for_exact_direct_requests(self):
        self.assertEqual(quick_plan('close this tab'),(['press control+w'],True))
        self.assertEqual(quick_plan('close the current window'),(['press alt+f4'],True))
        self.assertEqual(quick_plan('close this window'),(['press alt+f4'],True))
        self.assertEqual(quick_plan('close this tab and send the message'),(None,False))

    def test_short_spoken_approvals_need_the_wake_word(self):
        self.assertEqual(live_intent('Starfall, yes.',.9,'',True)[0],'approve')
        self.assertEqual(live_intent('Star fall go ahead',.9,'',True)[0],'approve')
        self.assertEqual(live_intent('Starfall, no',.9,'',True)[0],'deny')
        self.assertEqual(live_intent('yes',.9,'',True)[0],'ignore')


if __name__=='__main__':
    unittest.main()
