"""Smart app opening, planner context privacy, intent timing, audio device policy."""
from pathlib import Path
import sys
import unittest
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'desktop')]
import app_launcher
from intent import parse


class Launcher(unittest.TestCase):
    def test_spoken_names_match_start_menu_apps(self):
        shortcuts=app_launcher.start_menu_shortcuts()
        if 'google chrome' in shortcuts:self.assertEqual(app_launcher.find_shortcut('Chrome').stem.lower(),'google chrome')
        if 'visual studio code' in shortcuts:self.assertEqual(app_launcher.find_shortcut('VS Code').stem.lower(),'visual studio code')
        self.assertIsNone(app_launcher.find_shortcut('definitely not an installed app'))
    def test_uninstallers_and_admin_tools_are_never_chosen(self):
        for name in ('uninstall','administrator','readme'):
            found=app_launcher.find_shortcut(name)
            self.assertTrue(found is None or name not in found.stem.lower(),found)
    def test_planner_context_has_app_names_not_window_titles(self):
        titles=[title for _,_,title in app_launcher.app_windows() if len(title)>12]
        context=app_launcher.desktop_context()
        for title in titles:self.assertNotIn(title,context)


class AlreadyOpenApps(unittest.TestCase):
    """An app that is open or minimized is brought back, never started a second time."""
    windows=[(101,'code','starfall - Visual Studio Code'),(202,'chrome','YouTube - Google Chrome'),
             (303,'spotify','Spotify Premium')]

    def setUp(self):
        from unittest import mock
        self.patches=[mock.patch.object(app_launcher,'app_windows',lambda:list(self.windows)),
                      mock.patch.object(app_launcher.u,'IsIconic',lambda hwnd:hwnd in (202,303))]
        for p in self.patches:p.start()

    def tearDown(self):
        for p in self.patches:p.stop()

    def test_filler_words_are_not_part_of_the_name(self):
        for said in ('already Google Chrome','the already open Google Chrome','my minimized Chrome','Chrome again',
                     'the existing chrome window app','Google Chrome.'):
            self.assertEqual(app_launcher.find_window(said),(202,'YouTube - Google Chrome'),said)
        self.assertEqual(app_launcher.search_term('already Google Chrome'),'google chrome')
        self.assertEqual(app_launcher._clean('open'),'open')  # nothing but filler: keep what was said

    def test_running_app_is_switched_to_even_if_windows_refuses_the_focus(self):
        from unittest import mock
        with mock.patch.object(app_launcher,'activate',lambda hwnd:False), \
             mock.patch.object(app_launcher,'find_shortcut',side_effect=AssertionError('must not launch')):
            self.assertEqual(app_launcher.open_app('the already open Google Chrome'),('switched','YouTube - Google Chrome'))

    def test_planner_knows_which_apps_are_minimized(self):
        self.assertEqual(app_launcher.desktop_context(),'code, chrome (minimized), spotify (minimized)')
        self.assertEqual([stem for _,stem,_ in app_launcher.minimized_apps()],['chrome','spotify'])

    def test_worker_never_searches_windows_for_a_running_app(self):
        source=(ROOT/'desktop/worker.py').read_text(encoding='utf-8')
        start=source.index('async def open_smart');body=source[start:source.index('async def switch_to_tab')]
        self.assertIn('if window:',body)
        self.assertLess(body.index('if window:'),body.index("press cmd"),'a running app is handled before Windows search')
        self.assertNotIn('if window and activate',body)


class IntentTiming(unittest.TestCase):
    def test_timing_parse(self):
        self.assertEqual(parse('{"for_me":true,"kind":"act","request":"open Word","timing":"after"}')['timing'],'after')
        self.assertEqual(parse('{"for_me":true,"kind":"act","request":"open Word"}')['timing'],'now')
        self.assertEqual(parse('{"for_me":true,"kind":"weird"}')['kind'],'none')


class Playbook(unittest.TestCase):
    def test_playbook_only_names_supported_keys(self):
        from freefall.commands import parse_line
        text=(ROOT/'desktop/knowledge/windows_playbook.md').read_text(encoding='utf-8')
        for key in ('volumeup','volumedown','mute'):
            self.assertIn(key,text);self.assertEqual(parse_line('press '+key).verb,'press')
        self.assertNotIn('ms-settings:',text)  # the engine refuses non-web links


class EverydayCommands(unittest.TestCase):
    def test_names_resolve_to_fixed_targets(self):
        from daily_commands import resolve
        self.assertEqual(resolve('my Gmail'),('url','https://mail.google.com'))
        self.assertEqual(resolve('gmail in chrome'),('url','https://mail.google.com'))
        self.assertEqual(resolve('the camera app'),('uri','microsoft.windows.camera:'))
        self.assertEqual(resolve('bluetooth settings'),('uri','ms-settings:bluetooth'))
        self.assertEqual(resolve('gmail.com'),('url','https://gmail.com'))
        for name in ('cmd.exe','powershell','file:///c:/','javascript:alert(1)','notepad'):
            self.assertIsNone(resolve(name),name)

    def test_instant_phrases(self):
        from quick_commands import quick_plan
        self.assertEqual(quick_plan('open a new tab in Chrome')[0],['open "Chrome"','wait 700','press control+t'])
        self.assertEqual(quick_plan('open my application')[0],['press alt+x'])
        self.assertEqual(quick_plan('open the search box')[0],['press cmd+s'])
        self.assertEqual(quick_plan('go to the bottom')[0],['press control+end'])
        self.assertIsNone(quick_plan('go to the place where we met')[0])
        self.assertIsNone(quick_plan('search MrBeast on YouTube')[0])  # YouTube's own search box, step by step
        self.assertIsNone(quick_plan('search for MrBeast on YouTube and open his channel')[0])
        self.assertIsNone(quick_plan('search youtube for lofi music')[0])
        self.assertIsNone(quick_plan('Search Amazon for AirPods Pro 3')[0])  # Amazon's own box, as a plan step says it
        self.assertIsNone(quick_plan('search the Flipkart website for AirPods')[0])
        self.assertEqual(quick_plan('search for cheap flights')[0],['open "https://www.google.com/search?q=cheap+flights"'])
        self.assertIsNone(quick_plan('search MrBeast latest video on YouTube')[0])  # channel flow: planner
        self.assertEqual(quick_plan('show my LinkedIn notifications')[0],['open "linkedin notifications"'])

    def test_every_flow_command_parses(self):
        import re
        from freefall.commands import parse_line
        text=(ROOT/'desktop/knowledge/flows.md').read_text(encoding='utf-8')
        for line in re.findall(r'`((?:press|open|wait|type|say|done|answer) [^`]+)`',text):
            if '<' in line:continue
            self.assertTrue(getattr(parse_line(line),'verb',None),line)

    def test_search_term_for_windows_search(self):
        self.assertEqual(app_launcher.search_term('vs code'),'visual studio code')
        self.assertEqual(app_launcher.search_term('Spotify').lower(),'spotify')  # Windows search ignores case

    def test_every_playbook_command_parses(self):
        import re
        from freefall.commands import parse_line
        text=(ROOT/'desktop/knowledge/windows_playbook.md').read_text(encoding='utf-8')
        for line in re.findall(r'`((?:press|open|wait|type) [^`]+)`',text):
            if line in ('press keys','wait MS') or '<' in line or '"X"' in line or 'ADDRESS' in line:continue
            self.assertTrue(getattr(parse_line(line),'verb',None),line)


class NamedTabs(unittest.TestCase):
    TABS=[{'name':"What's New"},{'name':'(20) WhatsApp'},{'name':'(1) YouTube'},{'name':'(1) Feed | LinkedIn','selected':True}]

    def test_named_tabs_go_to_the_cursor(self):
        from quick_commands import match_tab, tab_request
        self.assertEqual(tab_request('close the LinkedIn tab'),('close','linkedin'))
        self.assertEqual(tab_request('switch to the YouTube tab'),('switch','youtube'))
        self.assertIsNone(tab_request('close this tab'))   # the current tab: Ctrl+W, no searching
        self.assertIsNone(tab_request('open a new tab'))
        self.assertEqual(match_tab('linking',self.TABS)['name'],'(1) Feed | LinkedIn')  # misheard name
        self.assertEqual(match_tab('whatsapp',self.TABS)['name'],'(20) WhatsApp')
        self.assertIsNone(match_tab('gmail',self.TABS))


class WindowButtons(unittest.TestCase):
    def test_window_and_tab_commands_go_to_the_cursor(self):
        from quick_commands import window_request
        self.assertEqual(window_request('Close the current tab.'),('close_tab',None))
        self.assertEqual(window_request('New tab'),('new_tab',None))
        self.assertEqual(window_request('Minimize the current tab.'),('minimize',None))
        self.assertEqual(window_request('Close it.'),('close',None))
        self.assertEqual(window_request('Nice. Close the camera.'),('close','camera'))
        self.assertEqual(window_request('Can you close Microsoft Edge please?'),('close','microsoft edge'))
        self.assertIsNone(window_request('close the LinkedIn tab'))   # a named tab: tab_request
        self.assertIsNone(window_request('I need to close the deal today'))


if __name__=='__main__':unittest.main(verbosity=2)
