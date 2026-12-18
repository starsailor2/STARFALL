"""Starfall's model layer: Codex subscription, API providers, local models, fallback.

Any provider the engine supports can be used ("vendor:model"). API keys are kept
in Windows Credential Manager (encrypted for this Windows account), never in
Starfall's database or settings, and are handed only to Starfall's own worker
processes through their environment. The engine reads them from there.

A chain lists providers in order. When one is unavailable (usage limit, rate
limit, bad or missing key, outage, network) *before it produced any output*,
the next one answers. Nothing is retried after a provider has started
answering, so a half-finished plan is never replayed on another model.
"""
import asyncio
import ctypes
from ctypes import wintypes
import os
import re

# label, default spec, environment variable for the key (None: no key), kind
CATALOG=[
    ('ChatGPT via Codex subscription','chatgpt:default',None,'subscription'),
    ('Claude (Anthropic API)','anthropic:claude-opus-5-5','ANTHROPIC_API_KEY','api'),
    ('Claude, fast (Anthropic API)','anthropic:claude-haiku-5-5','ANTHROPIC_API_KEY','api'),
    ('ChatGPT (OpenAI API)','openai:gpt-6-luna','OPENAI_API_KEY','api'),
    ('Gemini (Google API)','gemini:gemini-3.5-flash-lite','GEMINI_API_KEY','api'),
    ('OpenRouter (any model)','openrouter:anthropic/claude-haiku-5.5','OPENROUTER_API_KEY','api'),
    ('Local: Ollama','ollama:qwen3-vl:4b',None,'local'),
    ('Local: LM Studio','lmstudio:local-model',None,'local'),
]
KEY_VARS={'anthropic':'ANTHROPIC_API_KEY','claude':'ANTHROPIC_API_KEY','openai':'OPENAI_API_KEY',
          'openai-responses':'OPENAI_API_KEY','gemini':'GEMINI_API_KEY','google':'GEMINI_API_KEY',
          'openrouter':'OPENROUTER_API_KEY','deepseek':'DEEPSEEK_API_KEY'}
LOCAL={'ollama','lmstudio','vllm','openai-compatible','fake'}
SUBSCRIPTION={'chatgpt','codex'}
DEFAULT_CHAIN=['chatgpt:default']


def vendor(spec):return spec.split(':',1)[0].strip().lower()


def describe(spec):
    for label,default,_,_ in CATALOG:
        if spec==default:return label
    names={'anthropic':'Claude','claude':'Claude','openai':'OpenAI API','chatgpt':'Codex','codex':'Codex',
           'gemini':'Gemini','openrouter':'OpenRouter','ollama':'Ollama (local)','lmstudio':'LM Studio (local)'}
    return f"{names.get(vendor(spec),vendor(spec))} · {spec.split(':',1)[1] if ':' in spec else ''}".strip(' ·')


# ---- Windows Credential Manager -------------------------------------------
class _Credential(ctypes.Structure):
    _fields_=[('Flags',wintypes.DWORD),('Type',wintypes.DWORD),('TargetName',wintypes.LPWSTR),
              ('Comment',wintypes.LPWSTR),('LastWritten',wintypes.FILETIME),('CredentialBlobSize',wintypes.DWORD),
              ('CredentialBlob',ctypes.POINTER(ctypes.c_ubyte)),('Persist',wintypes.DWORD),
              ('AttributeCount',wintypes.DWORD),('Attributes',ctypes.c_void_p),
              ('TargetAlias',wintypes.LPWSTR),('UserName',wintypes.LPWSTR)]

_GENERIC=1;_PERSIST_LOCAL_MACHINE=2


def _target(env_name):return 'Starfall/'+env_name


def save_key(env_name,value):
    value=(value or '').strip()
    if not value:return delete_key(env_name)
    if not re.fullmatch(r'[\x21-\x7e]{8,512}',value):
        raise ValueError('That does not look like an API key (no spaces, 8–512 characters).')
    blob=value.encode('utf-16-le');buffer=(ctypes.c_ubyte*len(blob)).from_buffer_copy(blob)
    cred=_Credential(Type=_GENERIC,TargetName=_target(env_name),CredentialBlobSize=len(blob),
                     CredentialBlob=ctypes.cast(buffer,ctypes.POINTER(ctypes.c_ubyte)),
                     Persist=_PERSIST_LOCAL_MACHINE,UserName='Starfall')
    if not ctypes.windll.advapi32.CredWriteW(ctypes.byref(cred),0):
        raise OSError('Windows Credential Manager refused to store the key.')
    return True


def load_key(env_name):
    pointer=ctypes.POINTER(_Credential)()
    if not ctypes.windll.advapi32.CredReadW(_target(env_name),_GENERIC,0,ctypes.byref(pointer)):return ''
    try:
        cred=pointer.contents
        return ctypes.string_at(cred.CredentialBlob,cred.CredentialBlobSize).decode('utf-16-le')
    finally:ctypes.windll.advapi32.CredFree(pointer)


def delete_key(env_name):
    ctypes.windll.advapi32.CredDeleteW(_target(env_name),_GENERIC,0)
    return False


def has_key(env_name):return bool(os.environ.get(env_name) or load_key(env_name))


def key_hint(env_name):
    """Last four characters only, for display."""
    value=load_key(env_name)
    return ('…'+value[-4:]) if value else ''


def worker_env(base=None):
    """Environment for Starfall's own worker processes: saved keys added."""
    env=dict(os.environ if base is None else base)
    for name in sorted(set(KEY_VARS.values())):
        if not env.get(name):
            value=load_key(name)
            if value:env[name]=value
    return env


def usable(spec,env=None):
    env=os.environ if env is None else env
    v=vendor(spec)
    if v in LOCAL or v in SUBSCRIPTION:return True
    name=KEY_VARS.get(v)
    return bool(name and env.get(name))


def chain(settings,env=None):
    """Ordered provider specs to try. The primary always stays first."""
    specs=[settings.get('provider') or DEFAULT_CHAIN[0]]+list(settings.get('fallbacks') or [])
    out=[]
    for spec in specs:
        spec=str(spec).strip()
        if ':' in spec and spec not in out and (spec==specs[0] or usable(spec,env)):out.append(spec)
    return out


_FALLBACK=re.compile(r'usage limit|rate.?limit|\b429\b|\b5\d\d\b|overloaded|unavailable|timed? ?out|timeout|'
    r'not signed in|sign in|no \w+ api key|invalid.?api.?key|authentication|unauthori[sz]ed|\b401\b|\b403\b|'
    r'credit|quota|insufficient|billing|could not find a trusted codex|codex cli|connect|connection|network|'
    r'name resolution|getaddrinfo|connection refused|refused to connect|actively refused|took longer than|'
    r'model_not_found|not available in this build|stopped mid',re.I)


def should_fall_back(error):
    """True for 'this provider cannot answer right now' errors, not for content errors."""
    return bool(_FALLBACK.search(str(error)))


class FallbackProvider:
    """Looks like one engine provider; tries the chain in order until one answers.

    Switching is sticky for the rest of the task and happens only when the
    failing provider produced no output this turn. `on_switch(provider)` lets
    the caller re-derive per-provider state (the brain's coordinate space)."""

    def __init__(self,providers,on_switch=None,notify=None):
        if not providers:raise ValueError('No usable AI provider is configured.')
        self.providers=list(providers);self.index=0
        self.on_switch=on_switch;self.notify=notify;self.failures=[]

    @property
    def active(self):return self.providers[self.index]

    def __getattr__(self,name):
        # name, timing, coordinate_space, supports_images, model, ... of the active provider
        return getattr(self.providers[self.index],name)

    async def stream(self,messages,**kw):
        while True:
            produced=False
            try:
                async for chunk in self.active.stream(messages,**kw):
                    produced=True
                    yield chunk
                return
            except asyncio.CancelledError:raise
            except Exception as exc:
                if produced or not should_fall_back(exc) or self.index+1>=len(self.providers):
                    if self.failures:
                        raise RuntimeError(f'{exc} (also tried: {"; ".join(self.failures)})') from exc
                    raise
                self.failures.append(f'{self.active.name}: {str(exc)[:160]}')
                self.index+=1
                if self.notify:self.notify(self.failures[-1],self.active.name)
                if self.on_switch:self.on_switch(self.active)


def install():
    """Request tuning for current Claude models, applied in the worker process.

    Claude 5-family models always think, and thinking counts against max_tokens;
    the engine's small planner budget is raised so a reply is not cut short, and
    effort defaults to low (fast replies; STARFALL_ANTHROPIC_EFFORT overrides)."""
    from freefall.providers import anthropic
    if getattr(anthropic,'_starfall_tuned',False):return
    original=anthropic.build_payload
    def build_payload(model,messages,images,max_tokens):
        payload=original(model,messages,images,max_tokens)
        if re.match(r'claude-(?:opus|sonnet|haiku|fable|mythos)-5',model):
            payload['max_tokens']=max(int(payload.get('max_tokens') or 0),8000)
            payload['output_config']={'effort':os.environ.get('STARFALL_ANTHROPIC_EFFORT','low')}
        return payload
    anthropic.build_payload=build_payload
    anthropic._starfall_tuned=True
