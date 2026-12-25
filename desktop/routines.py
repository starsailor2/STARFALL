"""Explicit shortcuts. Only the reviewed steps and usage counters survive Live."""
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time
from daily_commands import SITES

DAY = 86400
STALE = 30 * DAY
REMIND = 7 * DAY


def clean(text):
    return ' '.join(text.split()).strip(' .,!?“”"')


def chrome_tabs(steps):
    """Only fixed website names can be launched without a Live session."""
    tabs = []
    for step in steps:
        hit = re.fullmatch(r'open (?:my )?(.+?) in (?:google )?chrome', clean(step), re.I)
        if not hit or hit[1].casefold() not in SITES:
            return []
        tabs.append(SITES[hit[1].casefold()])
    return tabs


def launch_tab(url):
    if url not in SITES.values() or not url.startswith('https://'):
        raise ValueError('Only a known website can open by voice while idle.')
    for folder in ('ProgramFiles', 'ProgramFiles(x86)', 'LOCALAPPDATA'):
        base = os.environ.get(folder)
        if not base:continue
        exe = Path(base) / 'Google/Chrome/Application/chrome.exe'
        if exe.is_file():
            return subprocess.Popen([str(exe), '--new-tab', url], creationflags=subprocess.CREATE_NO_WINDOW)
    raise FileNotFoundError('Google Chrome was not found.')


def spoken_trigger(text, names):
    """An entire utterance, with the actual wake word, never a substring or a fuzzy alias."""
    hit = re.fullmatch(r'(?:hey[\s,]+)?star\s*fall[\s,.!?]+(.+)', clean(text), re.I)
    if not hit:return None
    name = clean(hit[1]).casefold()
    return name if name in names else None


def memory_command(request):
    """Reserve a small, explicit vocabulary. Never fuzzy-match an action."""
    text = clean(request)
    if text.casefold() in ('show my routines', 'review my routines', 'show my memory', 'review memory'):
        return 'review', ''
    match = re.fullmatch(r'(?:remember|save) (?:that|this|the last task) as (.+)', text, re.I)
    if match:
        return 'save', clean(match[1])
    match = re.fullmatch(r'run (?:my )?routine (.+)', text, re.I)
    if match:
        return 'run', clean(match[1])


def checked(name, steps):
    name = clean(name)
    if not re.fullmatch(r"[\w][\w '’-]{0,47}", name):
        raise ValueError('Use a short spoken name, up to 48 letters or numbers.')
    if not isinstance(steps, (tuple, list)) or not 1 <= len(steps) <= 8:
        raise ValueError('Use one to eight steps, one per line.')
    if any(not isinstance(s, str) or not s.strip() or len(s) > 300 or len(s.splitlines()) != 1 for s in steps):
        raise ValueError('Each step needs one line of up to 300 characters.')
    if re.search(r'\b(?:password|passcode|api[ _-]?key|pin|otp|security code|secret|token)\b|(?:\d[ -]?){13,}',
                 ' '.join([name, *steps]), re.I):
        raise ValueError('Leave credentials and payment details out of routines.')
    return name, [s.strip() for s in steps]


class Routines:
    def __init__(self, path, clock=time.time):
        self.path = Path(path)
        self.clock = clock
        self.items = {}
        self.reminded = 0
        self.error = ''
        if self.path.exists():
            try:
                data = json.loads(self.path.read_text(encoding='utf-8'))
                if data['version'] != 1 or not isinstance(data['items'], dict):
                    raise ValueError()
                for key, row in data['items'].items():
                    name, steps = checked(row['name'], row['steps'])
                    if key != name.casefold() or steps != row['steps']:
                        raise ValueError()
                    for field in ('saved', 'used', 'kept', 'runs'):
                        if not isinstance(row[field], int) or row[field] < 0:
                            raise ValueError()
                self.reminded = int(data['reminded'])
                self.items = data['items']
            except (OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError):
                self.error = 'Could not read routines.json. Your file has been left untouched.'

    def _write(self, items, reminded=None):
        if self.error:
            raise ValueError(self.error)
        if reminded is None:
            reminded = self.reminded
        data = dict(version=1, items=items, reminded=reminded)
        with tempfile.NamedTemporaryFile('w', encoding='utf-8', dir=self.path.parent, delete=False) as f:
            tmp = Path(f.name)
            try:
                json.dump(data, f, ensure_ascii=False, indent=2)
                f.close()
                os.replace(tmp, self.path)
            finally:
                f.close()
                tmp.unlink(missing_ok=True)
        self.items, self.reminded = items, reminded

    def shortcuts(self):
        return [key for key, row in self.items.items()
                if row.get('shortcut') is True and chrome_tabs(row['steps'])]

    def save(self, name, steps, editing=None, *, shortcut=False):
        name, steps = checked(name, steps)
        key = name.casefold()
        if shortcut:
            if not chrome_tabs(steps):
                raise ValueError('For idle shortcuts use known sites, one per line, like “Open Gmail in Chrome”.')
            if memory_command(name) or key in ('stop', 'cancel', 'stop listening', 'pause', 'go to sleep', 'live off'):
                raise ValueError('This phrase is a Starfall control. Choose a different name.')
        items = self.items.copy()
        if key in items and key != editing:
            raise ValueError('That name is in use. Edit it in Memory or choose another.')
        if editing is not None:
            del items[editing]
        items[key] = dict(name=name, steps=steps, saved=int(self.clock()), used=0, kept=0, runs=0)
        if shortcut:items[key]['shortcut'] = True
        self._write(items)

    def update(self, key, action):
        items = self.items.copy()
        row = items[key]
        if action == 'forget':
            del items[key]
        elif action == 'keep':
            items[key] = dict(row, kept=int(self.clock()))
        elif action == 'used':
            items[key] = dict(row, used=int(self.clock()), runs=row['runs'] + 1)
        else:
            raise ValueError('Unknown routine action')
        self._write(items)

    def stale(self):
        cutoff = self.clock() - STALE
        return [key for key, row in self.items.items() if max(row['saved'], row['used'], row['kept']) <= cutoff]

    def reminder(self):
        now = int(self.clock())
        if now - self.reminded < REMIND:
            return ''
        count = len(self.stale())
        if not count:
            return ''
        self._write(self.items, now)
        what = '1 routine' if count == 1 else f'{count} routines'
        return f'Keep or forget {what} unused for 30 days?\nSay “Starfall, review memory” when ready.'
