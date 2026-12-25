"""Session decisions with no model: is this addressed to Starfall, can it be answered
locally at once, and should it be answered, shown (Guide) or done (Drive)."""
import ast
import datetime as dt
import operator
import re

from live_voice import normalized

_WAKE=re.compile(r'^\s*(?:hey\s+)?(?:free\s*fall|starr?\s*(?:fall|falls|faulk|full|ball|boy)|start\s*(?:fall|boy|ball)|stafford)[\s,.!?]*',re.I)
_ACT=re.compile(r'^(?:please\s+)?(?:open|close|click|double[- ]click|right[- ]click|type|press|focus|scroll|go back|go forward|'
    r'refresh|reload|zoom|switch|minimi[sz]e|maximi[sz]e|select|copy|paste|undo|redo|new tab|next tab|previous tab|'
    r'search for|google|launch|start|fill|send|save|move|drag|play|pause|mute|unmute|turn (?:on|off)|show desktop|'
    r'take a screenshot|write|delete|rename|create)\b',re.I)
_GUIDE=re.compile(r"^(?:where(?:'s| is| are| do| can)|how (?:do|can|would) i|show me|point (?:at|to|out)|which (?:button|one|icon|menu)|"
    r"circle|highlight|find (?:the|me)|walk me through|teach me)\b",re.I)
_QUESTION=re.compile(r"^(?:what|what's|whats|who|why|when|which|how|where|is|are|can|could|would|should|do|does|did|will|"
    r"explain|tell|summari[sz]e|translate|define|describe|read|help|give|list|compare|check|look|see|draft|reply|"
    r"rewrite|fix|calculate|convert)\b",re.I)


_DEEP=re.compile(r"\b(?:think (?:hard|deeply|carefully|it through)|deep(?:ly)?|research|analy[sz]e|analysis|compare|"
    r"pros and cons|in detail|step by step|plan (?:out|my|the|a)|debug|refactor|write (?:an?|the|me an?) "
    r"(?:essay|report|article|program|script|proposal|document|story))\b",re.I)


def depth(text):
    """'deep' for requests that need long thinking (sent to the Codex subscription), else 'fast' (API)."""
    return 'deep' if _DEEP.search(text or '') else 'fast'


def strip_wake(text):return _WAKE.sub('',text).strip()


def addressed(text,confidence,wake_required=False):
    """The request if this speech is meant for Starfall, else None.
    A wake word always counts; otherwise only requests and questions (not chatter)."""
    request=strip_wake(text)
    if not request:return None
    if request!=text.strip():return request  # "Starfall, ..."
    if wake_required or confidence<.45:return None
    if _ACT.match(request) or _GUIDE.match(request) or _QUESTION.match(request):return request
    return None


def route(text,takeover=False):
    """'act' (needs control), 'guide' (point and annotate, no input) or 'answer'."""
    request=strip_wake(text)
    if _GUIDE.match(request):return 'guide'
    if _ACT.match(request) and not re.match(r'^(?:write|draft|translate)\b.*\b(?:for me|email|reply|message|poem|summary)\b',request,re.I):
        return 'act'
    return 'answer'


def browser_request(text):
    """Parse a single explicit named browser action, without a model call."""
    text=re.sub(r'^please\s+','',text.strip(),flags=re.I)
    if '\n' in text:return None
    fill=re.fullmatch(r'fill\s+(.+?)\s+with\s+(.+)',text,re.I)
    if fill:
        label,value=fill.groups()
        verb='fill'
    else:
        action=re.fullmatch(r'(click|focus|press)\s+(.+)',text.rstrip('.!'),re.I)
        if not action:return None
        verb,label=action.groups()
        verb=verb.lower()
        if verb=='click':label=re.sub(r'^on\s+(?=the\s+)', '', label, flags=re.I)
        value=None
        if verb=='press' and not re.search(r'\s+(button|link|checkbox)$',label,re.I):return None
    label=re.sub(r'^the\s+','',label,flags=re.I).strip()
    role=None
    role_match=re.fullmatch(r'(.+?)\s+(button|link|checkbox|field|box)',label,re.I)
    if role_match:
        label,role=role_match.groups()
        role=role.lower()
    label=label.strip().strip('"').strip("'").strip('“”')
    if not label or len(label)>140 or label.casefold() in {'here','there','it','that','this'}:
        return None
    if re.fullmatch(r'[#\d ,]+',label) or re.search(r'\b(?:and then|then|next,|followed by)\b',label,re.I):
        return None
    if value and len(value)>=2 and (value[0],value[-1]) in {('"','"'),('“','”')}:
        value=value[1:-1]
    elif value and re.search(r'\band\s+(?:then\s+)?(?:click|press|submit|send|open|select|scroll|fill)\b',value,re.I):
        return None
    return ('click' if verb=='press' else verb,label,role,value)


# ---- instant local answers --------------------------------------------------
_OPS={ast.Add:operator.add,ast.Sub:operator.sub,ast.Mult:operator.mul,ast.Div:operator.truediv,
      ast.Pow:operator.pow,ast.Mod:operator.mod,ast.USub:operator.neg,ast.UAdd:operator.pos}
_WORDS=[(r'\bmultiplied by\b','*'),(r'\btimes\b','*'),(r'\bx\b','*'),(r'\bdivided by\b','/'),(r'\bover\b','/'),
        (r'\bplus\b','+'),(r'\bminus\b','-'),(r'\bto the power of\b','**'),(r'\bsquared\b','**2'),(r'\bcubed\b','**3'),
        (r'\bmod(?:ulo)?\b','%'),(r'×','*'),(r'÷','/'),(r'\^','**')]


def _evaluate(node):
    if isinstance(node,ast.Expression):return _evaluate(node.body)
    if isinstance(node,ast.Constant) and isinstance(node.value,(int,float)):return node.value
    if isinstance(node,ast.BinOp) and type(node.op) in _OPS:
        left,right=_evaluate(node.left),_evaluate(node.right)
        if isinstance(node.op,ast.Pow) and abs(right)>100:raise ValueError('exponent too large')
        return _OPS[type(node.op)](left,right)
    if isinstance(node,ast.UnaryOp) and type(node.op) in _OPS:return _OPS[type(node.op)](_evaluate(node.operand))
    raise ValueError('not arithmetic')


def _number(value):
    if isinstance(value,float) and value.is_integer():value=int(value)
    if isinstance(value,float):return f'{value:,.6g}' if abs(value)>=1e6 else f'{round(value,6):,}'
    return f'{value:,}'


def local_answer(text,now=None):
    """Answer at once without a model, or None."""
    now=now or dt.datetime.now()
    q=normalized(strip_wake(text)).replace('freefall ','').strip(' ?')
    if re.fullmatch(r"(?:what(?:'s| is)? )?(?:the )?(?:current )?time(?: is it)?(?: now)?|what time is it(?: now)?",q):
        return f'It’s **{now.strftime("%I:%M %p").lstrip("0")}**.'
    if re.fullmatch(r"(?:what(?:'s| is)? )?(?:the |today's )?date(?: today)?|what is today's date|what day is (?:it|today)(?: today)?|what's the day today",q):
        return f'Today is **{now.strftime("%A, %d %B %Y").replace(" 0"," ")}**.'
    percent=re.fullmatch(r"(?:what is |what's |calculate )?(\d+(?:\.\d+)?) ?(?:percent|%) of (\d+(?:\.\d+)?)",q)
    if percent:return f'{percent[1]}% of {percent[2]} is **{_number(float(percent[1])*float(percent[2])/100)}**.'
    root=re.fullmatch(r"(?:what is |what's )?(?:the )?square root of (\d+(?:\.\d+)?)",q)
    if root:return f'√{root[1]} = **{_number(float(root[1])**.5)}**.'
    math_text=re.sub(r"^(?:what is|what's|whats|calculate|compute|how much is)\s+","",text.strip().rstrip('?'),flags=re.I)
    math_text=strip_wake(math_text)
    for pattern,symbol in _WORDS:math_text=re.sub(pattern,symbol,math_text,flags=re.I)
    if re.fullmatch(r'[\d\s.+\-*/%()]+',math_text) and re.search(r'\d\s*[-+*/%]\s*[\d(]',math_text):
        try:
            value=_evaluate(ast.parse(math_text.replace(',',''),mode='eval'))
            return f'{" ".join(math_text.split())} = **{_number(value)}**'
        except (ValueError,SyntaxError,ZeroDivisionError,OverflowError):return None
    return None
