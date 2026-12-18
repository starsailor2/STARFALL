"""On-screen session decisions: addressed speech, instant local answers, routing."""
import datetime as dt
from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'desktop'))
from session_router import addressed, local_answer, route


class Addressed(unittest.TestCase):
    def test_requests_and_questions_are_for_starfall(self):
        for text in ('what is this error','how do I export this as PDF','open Notepad','explain this chart',
                     'where is the save button','summarize this page'):
            self.assertEqual(addressed(text,.8),text)
    def test_wake_word_always_counts_and_is_removed(self):
        self.assertEqual(addressed('Starfall, my friend said hi',.4),'my friend said hi')
        self.assertEqual(addressed('Starr fall what time is it',.9),'what time is it')
        self.assertEqual(addressed('Hey start boy, how are you?',.95),'how are you?')  # heard on 17 Dec
        self.assertIsNone(addressed('start the timer when I say so',.9,wake_required=True))
    def test_chatter_is_ignored(self):
        for text in ('we had a nice lunch','yeah totally','the meeting ran late again'):
            self.assertIsNone(addressed(text,.9),text)
        self.assertIsNone(addressed('what is this',.3))  # too unsure
        self.assertIsNone(addressed('open Notepad',.9,wake_required=True))  # while Starfall is speaking


class Route(unittest.TestCase):
    def test_routes(self):
        self.assertEqual(route('where is the export button'),'guide')
        self.assertEqual(route('how do I change the font'),'guide')
        self.assertEqual(route('open Spotify and play jazz'),'act')
        self.assertEqual(route('click the blue button'),'act')
        self.assertEqual(route('what does this error mean'),'answer')
        self.assertEqual(route('write a reply to my professor for me'),'answer')
        self.assertEqual(route('Starfall, scroll down'),'act')


class LocalAnswers(unittest.TestCase):
    now=dt.datetime(2026,12,17,16,5)
    def test_time_and_date(self):
        self.assertEqual(local_answer('what time is it',self.now),'It’s **4:05 PM**.')
        self.assertEqual(local_answer('Starfall, what is the date today?',self.now),'Today is **Thursday, 17 December 2026**.')
        self.assertIn('Thursday',local_answer('what day is it',self.now))
    def test_math(self):
        self.assertEqual(local_answer('what is 23 times 17'),'23 * 17 = **391**')
        self.assertEqual(local_answer('15 percent of 80'),'15% of 80 is **12**.')
        self.assertEqual(local_answer('what is the square root of 144'),'√144 = **12**.')
        self.assertEqual(local_answer('(2 + 3) ^ 2'),'(2 + 3) ** 2 = **25**')
        self.assertEqual(local_answer('10 divided by 4'),'10 / 4 = **2.5**')
    def test_not_local(self):
        for text in ('what is the capital of France','what time does the store open','2 ** 99999','1/0',
                     'what is __import__("os")'):
            self.assertIsNone(local_answer(text),text)


if __name__=='__main__':unittest.main(verbosity=2)
