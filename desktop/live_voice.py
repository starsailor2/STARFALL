"""Local Live intent and echo filtering, independent of GUI and providers."""
import re
import unicodedata
from difflib import SequenceMatcher


# Dictation renders the wake word in several ways ("Starr fall", "Star Faulk").
_WAKE_VARIANTS=re.compile(r"^(?:hey )?(?:starr? ?(?:fall|falls|faulk|full|ball|boy)|start ?(?:fall|boy|ball)|stafford|free ?fall)\b")


def normalized(text):
    text=unicodedata.normalize('NFKC',text).casefold()
    result=' '.join(re.findall(r"[\w']+",text))
    return _WAKE_VARIANTS.sub('freefall',result).replace('starfall','freefall')


# Voice shortcuts handled inside Starfall itself: no model, no screen, instant.
_CHAT_COMMANDS={
    'new conversation':'new_chat','new chat':'new_chat','start a new conversation':'new_chat',
    'read that again':'read_again','read it again':'read_again','repeat that':'read_again',
    'copy that':'copy_answer','copy the answer':'copy_answer','copy':'copy_answer',
    'stop talking':'quiet','be quiet':'quiet','quiet':'quiet','shut up':'quiet',
    "what's on my screen":'ask_screen','what is on my screen':'ask_screen','explain my screen':'ask_screen',
    'share my screen':'share_screen','take over':'take_over','end control':'end_control',
}


def chat_command(text):
    """Name of a local Starfall voice shortcut, or None. The wake word is optional."""
    norm=normalized(text).removeprefix('freefall ').strip()
    return _CHAT_COMMANDS.get(norm)


def is_echo(text,spoken):
    text,spoken=normalized(text),normalized(spoken)
    if not text or not spoken:return False
    if len(text)>=5 and (text in spoken or spoken in text):return True
    return len(text.split())>=3 and SequenceMatcher(None,text,spoken).ratio()>=.72


def live_intent(text,confidence=1,spoken='',approval_pending=False,speaking=False):
    """(intent, request). Approval voice phrases require an explicit wake word."""
    norm=normalized(text)
    if not norm:return 'ignore',''
    stop=norm.removeprefix('freefall ').strip()
    if stop in ('stop','stop now','cancel','cancel task','stop everything','pause'):
        return 'stop',''
    if stop in ('stop listening','turn off live','live off','go to sleep'):
        return 'live_off',''
    if is_echo(text,spoken):return 'ignore',''
    if speaking and not norm.startswith('freefall '):return 'ignore',''
    if approval_pending:
        if norm in ('freefall cancel action','freefall deny action','freefall no','freefall no thanks','freefall cancel',
                    'freefall dont','freefall don t'):
            return 'deny',''
        if norm in ('freefall confirm action','freefall approve action','freefall yes','freefall yes do it',
                    'freefall go ahead','freefall do it','freefall allow') and confidence>=.6 and not speaking:
            return 'approve',''
        return 'ignore',''
    if confidence<.35:return 'review',text
    request=re.sub(r"^\s*(?:hey\s+)?(?:free\s*fall|starr?\s*(?:fall|falls|faulk|full|ball|boy)|start\s*(?:fall|boy|ball)|stafford)[\s,.!]+","",text,flags=re.I).strip()
    # Normal conversation that is not a request never starts a screen task.
    command=re.compile(r'^(?:please|can|could|would|will|open|close|click|double|right|type|press|scroll|'
        r'next|previous|zoom|again|another|go|find|search|show|explain|what|how|where|why|'
        r'add|book|tell|reply|write|read|move|select|copy|paste|undo|redo|make|help|switch|change|fill|send|save|'
        r'launch|start|refresh|reload|minimize|maximize|page|new)\b',re.I)
    if request and (request!=text or command.match(request)):
        return 'request',request
    return 'ignore',''
