"""Exact user commands that need no visual model round trip."""
import json
import re
from urllib.parse import quote_plus

# Whole-request phrases -> one local key chord. Upstream freefall.instant already
# covers scrolling, tabs, zoom, back/forward, reload, find, undo, open and type.
_KEYS={
    'scroll to the top':'control+home','go to the top':'control+home','top of the page':'control+home',
    'scroll to the bottom':'control+end','go to the bottom':'control+end','bottom of the page':'control+end',
    'minimize window':'cmd+down','minimize this window':'cmd+down','minimize':'cmd+down',
    'maximize window':'cmd+up','maximize this window':'cmd+up','maximize':'cmd+up',
    'show desktop':'cmd+d','show the desktop':'cmd+d',
    'switch window':'alt+tab','switch windows':'alt+tab','switch to the next window':'alt+tab','next window':'alt+tab',
    'copy':'control+c','copy that':'control+c','copy this':'control+c',
    'paste':'control+v','paste it':'control+v','paste that':'control+v',
    'select all':'control+a','redo':'control+y','redo that':'control+y',
    # Windows itself
    'open the search box':'cmd+s','open search':'cmd+s','open windows search':'cmd+s','search box':'cmd+s',
    'windows search':'cmd+s','open start':'cmd','open the start menu':'cmd','open start menu':'cmd','start menu':'cmd',
    'task view':'cmd+tab','open task view':'cmd+tab','take a screenshot':'cmd+shift+s','screenshot':'cmd+shift+s',
    'snip':'cmd+shift+s','clipboard history':'cmd+v','open clipboard history':'cmd+v','open clipboard':'cmd+v',
    'emoji':'cmd+.','open emoji':'cmd+.','open the emoji panel':'cmd+.','voice typing':'cmd+h',
    'start voice typing':'cmd+h','open file explorer':'cmd+e','open explorer':'cmd+e','open settings':'cmd+i',
    'open notifications':'cmd+n','notifications':'cmd+n','open quick settings':'cmd+a','lock the computer':'cmd+l',
    'lock my computer':'cmd+l','lock the screen':'cmd+l','lock screen':'cmd+l',
    # a personal shortcut: "open my application" presses Alt+X (change or remove for your own setup)
    'open my application':'alt+x','open my app':'alt+x','press alt x':'alt+x','alt x':'alt+x','open alt x':'alt+x',
}

# "open a new tab in Chrome": bring the browser forward (or open it), then the tab key.
_BROWSER_TAB=re.compile(r'(?:open )?(?:a )?new (?:chrome |edge |browser )?tab(?: in| on)? (chrome|google chrome|edge|the browser|browser)')
_BROWSER_WINDOW=re.compile(r'(?:open )?(?:a )?new (?:chrome |edge |browser )?window(?: in| on)? (chrome|google chrome|edge|the browser|browser)')
_INCOGNITO=re.compile(r'(?:open )?(?:an? )?(?:incognito|private) (?:window|tab)(?: in (chrome|google chrome|edge))?')


_NAMED_TAB=re.compile(r"(close|switch to|go to|open|show)(?: me)? (?:the |my )?(.+?) tab$")
_NOT_A_NAME={'this','that','current','the current','last','new','a new','next','previous','other'}


def tab_request(text):
    """("close" | "switch", name) for a request about one tab by name ("close the LinkedIn tab"), else None.
    Where that tab is on screen decides the click, so these go to the cursor, not a shortcut."""
    value=re.sub(r'^(?:please |can you |could you )','',text.strip().rstrip('.!?').lower())
    found=_NAMED_TAB.fullmatch(value)
    if not found or found[2] in _NOT_A_NAME:return None
    return ('close' if found[1]=='close' else 'switch'),found[2]


_POLITE=re.compile(r"^(?:please |can you |could you |would you |hey starfall,? |starfall,? )+|(?:,? please)$")
_ACTIONS={'close':'close','minimize':'minimize','minimise':'minimize','maximize':'maximize','maximise':'maximize',
          'restore':'restore'}
_HERE=r'(?:this|that|the|my|current|the current)'


def window_request(text):
    """A request about the front window or one tab, done with the cursor on the real buttons.
    (action, app name or None); actions: close_tab, new_tab, close, minimize, maximize, restore. Else None."""
    sentences=[x for x in re.split(r'[.!?]+\s*',text.strip().lower()) if x.strip()]
    value=_POLITE.sub('',sentences[-1] if sentences else '').strip()  # "Nice. Close the camera." -> the last one
    if re.fullmatch(rf'close (?:{_HERE} )?tab',value):return 'close_tab',None
    if re.fullmatch(r'(?:open |add )?(?:a )?new tab',value):return 'new_tab',None
    found=re.fullmatch(rf'(close|minimi[sz]e|maximi[sz]e|restore)(?: {_HERE})?(?: (?:window|app|application|tab|screen|it))?',value)
    if found:return _ACTIONS[found[1]],None
    found=re.fullmatch(r'(close|minimi[sz]e|maximi[sz]e|restore) (?:the |my )?(.+?)(?: window| app| application)?',value)
    if found and found[2] not in _NOT_A_NAME and not found[2].endswith(' tab') and len(found[2])>=3:
        return _ACTIONS[found[1]],found[2]
    return None


def match_tab(name,tabs):
    """The tab whose title best matches a spoken name ("linking" finds "Feed | LinkedIn"), or None."""
    from difflib import SequenceMatcher
    want=re.findall(r'\w+',name.lower())
    best,score=None,0.0
    for tab in tabs:
        words=re.findall(r'\w+',tab.get('name','').lower())
        if not words or not want:continue
        value=sum(max(SequenceMatcher(None,w,t).ratio() for t in words) for w in want)/len(want)
        if value>score+.01 or (abs(value-score)<=.01 and tab.get('selected')):best,score=tab,value
    return best if score>=.72 else None


_PARTS=re.compile(r'\s+[-|·—/:]\s+|:\s+')
_COUNT=re.compile(r'^\(\d+\+?\)\s*')       # "(3) YouTube": unread counts
_CHROME_NOTE=re.compile(r'\s+-\s+(?:high )?(?:memory usage|audio playing|camera or microphone recording).*$')
_RESULTS_PAGE=('google search','bing','search','duckduckgo','yahoo search')


def _bare(part):
    """One part of a title as a site name: "Amazon.in" -> "amazon", "Flipkart.com" -> "flipkart"."""
    return re.sub(r'\.(?:com|in|org|net|co\.in|ai|io)$','',_COUNT.sub('',part.strip())).strip()


def site_tab(name,tabs):
    """The open tab showing the known site the user named ("open Amazon"), or None. Only a site's front page is
    switched to (a deep link such as LinkedIn notifications opens as asked). A tab counts when the site's name is a
    whole part of its title ("Feed | LinkedIn", "Amazon.in: AirPods", "Title - YouTube") or it is the site's own home
    page title; a search-results page that mentions the site ("Amazon for AirPods - Google Search") is not it."""
    from daily_commands import HOME_TITLES,is_home,resolve,site_marks
    found=resolve(name)
    if not found or found[0]!='url' or not is_home(found[1]):return None
    url=found[1].rstrip('/');marks=site_marks(url);homes=HOME_TITLES.get(url,())
    best,rank=None,0
    for tab in tabs:
        title=_CHROME_NOTE.sub('',_COUNT.sub('',tab.get('name','').strip().lower()))
        parts=[_bare(p) for p in _PARTS.split(title) if p.strip()]
        if not parts:continue
        if parts[-1] in _RESULTS_PAGE and parts[-1] not in marks:continue  # a search about the site, not the site
        value=2 if parts[-1] in marks or any(title.startswith(h) for h in homes) else 1 if any(p in marks for p in parts) else 0
        if value>rank or (value==rank and value and tab.get('selected')):best,rank=tab,value
    return best


class PlanTabs:
    """The browser tabs a step plan opened for itself (by UI Automation id, which stays while the tab lives).
    Inside that plan the next site or search loads in such a tab instead of piling up new ones. A tab the user had
    open before the plan is never navigated away from: then a new tab is opened."""
    def __init__(self):
        self.plan,self.ids=None,set()

    def begin(self,plan):
        """Each run says which plan it belongs to (None: a single request). A new plan owns no tabs yet."""
        if plan!=self.plan:self.plan,self.ids=plan,set()

    def owns(self,tab):
        return bool(self.plan and tab and tab.get('id') and tab['id'] in self.ids)

    def opened(self,before,tabs):
        """After a link opened: the selected tab is this plan's when it was not open before. True if it was."""
        tab=next((t for t in tabs if t.get('selected')),None)
        if self.plan and before is not None and tab and tab.get('id') and tab['id'] not in before:
            self.ids.add(tab['id']);return True
        return False

    def where(self,tabs):
        """Where the next link of this plan loads: 'here' (the selected tab is the plan's own) or 'new'."""
        return 'here' if self.owns(next((t for t in tabs if t.get('selected')),None)) else 'new'


_VERB=(r'(?:open|close|click|play|search|go|type|scroll|show|select|press|subscribe|like|send|save|find|check|'
       r'switch|start|write|reply|download|watch|read|turn|tell|copy|paste|share|pick|choose)')
_MULTI=re.compile(rf'\b(?:and then|then|after that|afterwards)\b|\band\s+{_VERB}\b|,\s*{_VERB}\b')


def multi_step(text):
    """Several actions in one request ("search X on YouTube and open his channel"): the step planner's job."""
    return bool(_MULTI.search(text.lower()))


def site_named(text):
    """A site the user named for the search ("... on Amazon"): its own search box is used, not Google."""
    from daily_commands import resolve
    value=text.lower().rstrip('.!?')
    # "... on Amazon", or the site first as plan steps say it: "Amazon for AirPods" (from "search Amazon for AirPods")
    found=(re.search(r'\b(?:on|in|at|from) (?:the )?([a-z][\w .-]{1,30}?)(?: website| site| app)?$',value) or
           re.match(r'(?:the )?([a-z][\w.-]{1,30}?)(?: website| site| app)? for \S',value))
    return bool(found and (resolve(found[1]) or found[1] in ('youtube','amazon','flipkart','wikipedia','github','reddit')))


def quick_plan(text):
    value=re.sub(r'^(?:please )','',text.strip().rstrip('.!').lower())
    if multi_step(value):return None,False
    if re.fullmatch(r'close (?:(?:this|that|the(?: current)?|current) )?tab',value):
        return ['press control+w'],True
    if re.fullmatch(r'close (?:(?:this|that|the(?: current)?|current) )?(?:window|app|application)',value):
        return ['press alt+f4'],True
    if value in ('new tab','open a new tab','open new tab'):
        return ['press control+t'],False
    if value in _KEYS:
        return ['press '+_KEYS[value]],False
    for pattern,keys in ((_BROWSER_TAB,'control+t'),(_BROWSER_WINDOW,'control+n'),(_INCOGNITO,'control+shift+n')):
        found=pattern.fullmatch(value)
        if found:
            browser='Edge' if 'edge' in (found[1] or '') else 'Chrome'
            return ['open '+json.dumps(browser),'wait 700','press '+keys],False
    switch=re.fullmatch(r'(?:switch|go|change) (?:over )?to (?:the )?(.+?)(?: app| window)?',value)
    if switch:
        # Only real apps and known sites; "go to the bottom" and the like stay with the planner.
        from app_launcher import find_shortcut,find_window
        from daily_commands import resolve
        name=switch[1]
        if resolve(name) or find_window(name) or find_shortcut(name):
            return ['open '+json.dumps(name)],False
    # Searching inside a site (YouTube, Amazon...) is done in that site's own search box, step by step: the planner.
    page=re.fullmatch(r'(?:open|show|check|go to|pull up|bring up)(?: me)?(?: my| the)? (.+)',value)
    if page:
        from daily_commands import resolve
        if resolve(page[1]):return ['open '+json.dumps(page[1])],False
    found=re.fullmatch(r'(?:search (?:the web )?(?:for )?|google )(.+)',text.strip(),re.I)
    if found and '\n' not in found[1] and not site_named(found[1]) and 'youtube' not in found[1].lower():
        address='https://www.google.com/search?q='+quote_plus(found[1].strip())
        return ['open '+json.dumps(address)],False
    return None,False
