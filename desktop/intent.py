"""Natural-language intent: is this speech for Starfall, and does it want an answer,
a pointer on screen (guide) or an action? A fast model call with a strict JSON reply;
callers fall back to session_router's rules when no model is available."""
import asyncio
import json
import re

PROMPT=('You route speech heard by Starfall, a voice assistant that works the user\'s Windows PC with the mouse '
    'and keyboard. There are no modes: Starfall either does things on the computer or answers in words. The microphone '
    'also picks up other people, TV and the user thinking aloud.\n'
    'Decide:\n'
    'The user switched Starfall on to give it instructions, so assume speech is for it unless it is clearly said '
    'to someone else or is chit-chat. A short phrase naming an app, site, setting or something on screen ("Notepad", '
    '"YouTube", "their channel", "the second one") is a request, usually continuing the previous one: for_me true.\n'
    '- for_me: true only if the words are addressed to the assistant (a request or question about the computer, '
    'the screen, apps, files, the web, or general knowledge). Words to another person (family, a call, '
    'physical-world chores like doors, chargers, pets, food), chit-chat, thanks and fillers are false. '
    'The wake word "Starfall" makes it true; speech recognition often mishears it as "Star fall", "Starboy", '
    '"start boy", "star ball", "Staff on" or "Start for", which count too.\n'
    '- kind: "act" = anything to be done on the computer: open, close, switch, click, press, type, scroll, search '
    '(on the web or inside a site or app), play, go to, sign in, fill, send, save, change a setting, use the cursor; '
    'also indirect wishes ("this text is too small", "I need Notepad open") and follow-ups like "click on that", '
    '"open the second one", "use the cursor". When in doubt between act and answer, choose act. '
    '"guide" = the user wants to be shown where or how to do something themselves (where is, how do I, show me, '
    'point out). "answer" = a pure question answered in words (facts, explain, summarize, translate, write text '
    'for them, what is on the screen). "none" = not for the assistant, or cancelling.\n'
    '- request: the request as one short clear instruction (no wake word), keeping every name the user said.\n'
    '- steps (only for act): the request broken into the ordered steps a person would do on screen, each a '
    'complete instruction that names its app, site and target, so it makes sense on its own. Use the site\'s own '
    'search box when the user names a site (never Google for it), reuse an open tab, and click results with the '
    'cursor. Example: "search for MrBeast on YouTube and open his channel" -> ["Open YouTube", "Click YouTube\'s '
    'search box, type MrBeast and press Enter", "Click the MrBeast channel (its name or round picture) in the '
    'YouTube results"]. One step only when it really is one action ("open Notepad" -> ["Open Notepad"]). At most 6.\n'
    '- timing (only matters when the context says Starfall is busy): "now" if it corrects, replaces or cancels the '
    'current task ("no, use Edge", "actually open Word instead"); "after" if it is a further step or a separate '
    'request that should wait ("then save it", "also open Notepad").\n'
    '- depth: "deep" only when the request needs long careful thinking: research, analysis, comparing options, '
    'writing a long piece, code. Opening, clicking, searching, typing, quick facts and short answers are "fast".\n'
    'Reply with JSON only: {"for_me": true|false, "kind": "act"|"guide"|"answer"|"none", "request": "...", '
    '"steps": ["..."], "timing": "now"|"after", "depth": "fast"|"deep"}')


def parse(text):
    match=re.search(r'\{.*\}',text or '',re.S)
    if not match:raise ValueError('no JSON in the intent reply')
    data=json.loads(match[0])
    kind=data.get('kind') if data.get('kind') in ('act','guide','answer','none') else 'none'
    for_me=bool(data.get('for_me')) and kind!='none'
    return {'for_me':for_me,'kind':kind if for_me else 'none','request':str(data.get('request') or '').strip(),
            'timing':'after' if data.get('timing')=='after' else 'now',
            'depth':'deep' if data.get('depth')=='deep' else 'fast',
            'steps':[str(x).strip() for x in (data.get('steps') or []) if str(x).strip()][:6] if kind=='act' else []}


async def classify(provider,text,context='',timeout=7.0):
    """{'for_me','kind','request'} from a model; raises on failure (the caller falls back)."""
    from freefall.types import Message
    from freefall.providers import chatgpt
    user=f'Heard: "{text}"'+(f'\nContext: {context}' if context else '')
    messages=[Message('system',PROMPT),Message('user',user)]
    async def run():
        if isinstance(provider,chatgpt.ChatGPTProvider):
            from conversation import stream_codex_text
            return await stream_codex_text(provider,messages,[],lambda _:None,timeout=timeout)
        out=[]
        async for chunk in provider.stream(messages,max_tokens=400):out.append(str(chunk))
        return ''.join(out)
    return parse(await asyncio.wait_for(run(),timeout))
