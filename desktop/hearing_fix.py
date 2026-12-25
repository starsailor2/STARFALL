"""Fix the words speech models predictably mishear: the wake word and the names of apps and sites.

Names are only corrected where a name is expected ("open …", "switch to …", "close the … tab", "on …"),
and only to a name Starfall already knows, so ordinary sentences are never rewritten.
"""
from difflib import SequenceMatcher
import re

# "Starfall" as heard on this PC's recordings: "Staff on", "Start for", plus the usual variants.
WAKE = re.compile(r"^\s*(hey[\s,]+)?(?:(star\s*fall|staff\s*fall|start\s*fall|star\s*full|stafford|starfold|startful)"
                  r"|(staff\s*(?:on|all)|start\s*(?:for|full)|star\s*(?:for|ford)|stuff\s*all))\b[\s,.!?]*", re.I)
# "Start for…" and "Staff on…" are ordinary words too: they count as "Starfall" only before something said to it.
ADDRESSED = re.compile(r"^(?:yes|no|yeah|nope|ok|okay|open|close|search|play|go|switch|show|check|find|stop|cancel|confirm|"
                       r"what|what's|how|where|who|when|why|can|could|scroll|type|turn|write|send|take|new|zoom|copy|paste|"
                       r"click|read|tell|explain|launch|start|help|please|remember|run|review)\b", re.I)
# Sound-alikes too far from the name for fuzzy matching.
ALIASES = {'mr b': 'MrBeast', 'mr b s': 'MrBeast\'s', 'mr bee': 'MrBeast', 'mr bees': 'MrBeast\'s', 'mister b': 'MrBeast',
           'mr beast s': 'MrBeast\'s', 'mister beast s': 'MrBeast\'s', 'linking': 'LinkedIn', 'vs port': 'VS Code', 'vs pod': 'VS Code', 'vs court': 'VS Code', 'vs cord': 'VS Code', 'vs cold': 'VS Code',
           'bs code': 'VS Code', 'vis code': 'VS Code', 'v s code': 'VS Code', 'chart gpt': 'ChatGPT',
           'chat gbt': 'ChatGPT', 'linked in': 'LinkedIn', 'whats app': 'WhatsApp', 'mr beast': 'MrBeast',
           'mister beast': 'MrBeast', 'you tube': 'YouTube', 'g mail': 'Gmail', 'note pad': 'Notepad',
           'file exploder': 'File Explorer'}
NAMES = ['Starfall', 'VS Code', 'ChatGPT', 'LinkedIn', 'WhatsApp', 'MrBeast', 'YouTube', 'Gmail', 'Notion', 'Claude',
         'Notepad', 'File Explorer', 'Chrome', 'Google', 'Downloads', 'Documents', 'Calculator', 'Settings', 'Bluetooth',
         'Instagram', 'Spotify', 'Discord', 'Netflix', 'Amazon', 'Flipkart', 'GitHub', 'Outlook', 'Teams', 'Zoom']
# Where a name follows: "open X", "switch to the X tab", "search for Y on X", "close X".
CONTEXT = re.compile(r"\b(?:open|launch|start|close|switch to|go to|show|check|play|search for|search|find|type|on|in)\s+(?:the\s+|my\s+)?", re.I)

_vocabulary = None


def vocabulary():
    """Known names: the fixed list, the sites and Windows apps Starfall opens by name, and the Start menu."""
    global _vocabulary
    if _vocabulary is None:
        names = list(NAMES)
        try:
            from daily_commands import SITES, WINDOWS_APPS
            names += [n for n in list(SITES) + list(WINDOWS_APPS) if not n.startswith(('my ', 'the '))]
        except Exception:pass
        try:
            from app_launcher import installed_apps
            names += installed_apps(200)
        except Exception:pass
        seen, _vocabulary = set(), []
        for name in names:
            key = re.sub(r'[^a-z0-9]', '', name.lower())
            if len(key) >= 4 and key not in seen:seen.add(key); _vocabulary.append((key, name))
    return _vocabulary


EXACT = object()


def closest(phrase):
    """The known name this phrase was meant to be, EXACT when it already is one, else None."""
    alias = ALIASES.get(' '.join(re.findall(r"[a-z0-9]+", phrase.lower())))
    if alias:return alias
    key = re.sub(r'[^a-z0-9]', '', phrase.lower())
    if len(key) < 4:return None
    if any(known == key for known, _ in vocabulary()):return EXACT
    if len(key) < 5:return None
    best, score = None, 0.0
    for known, name in vocabulary():
        if known[0] != key[0] or abs(len(known) - len(key)) > 3:continue
        value = SequenceMatcher(None, key, known).ratio()
        if value > score:best, score = name, value
    return best if score >= .84 else None


def fix(text):
    """Wake word first, then names in name positions. Returns the corrected sentence."""
    text = re.sub(r"^(?:(?:uh|um|er|ah|hmm|mm)\b[\s,.]*)+", '', text.strip(), flags=re.I)  # fillers before the request
    if text:text = text[0].upper() + text[1:]
    found = WAKE.match(text)
    if found and found[3] and not ADDRESSED.match(text[found.end():].strip() or 'yes'):found = None
    if found:
        rest = text[found.end():].strip()
        text = ('Hey ' if found[1] else '') + 'Starfall' + (', ' + rest if rest else '')
    out, last = [], 0
    for match in CONTEXT.finditer(text):
        if match.end() < last:continue
        tail = text[match.end():]
        words = re.findall(r"[\w'’.-]+", tail)[:3]
        for n in range(1, len(words) + 1):  # shortest first; stop at a name that is already right
            span = re.match(r"\W*" + r"\W+".join(re.escape(w) for w in words[:n]), tail)
            if not span:continue
            name = closest(span.group(0).strip(' .,!?'))
            if name is EXACT:break
            if name:
                out.append(text[last:match.end()] + name)
                last = match.end() + span.end()
                trailing = text[last:last + 1]
                if trailing and trailing not in ' .,!?':out.append(' ')
                break
    out.append(text[last:])
    return ''.join(out)
