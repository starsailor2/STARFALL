"""Smart app opening for Windows: switch to a running app's window when there is one,
otherwise launch it from the Start menu. Also lists open windows and installed apps so
the planner knows what is on this PC."""
import ctypes
from ctypes import wintypes
import os
from pathlib import Path
import re

u=ctypes.windll.user32;k=ctypes.windll.kernel32
u.GetForegroundWindow.restype=wintypes.HWND
k.OpenProcess.restype=wintypes.HANDLE
k.CloseHandle.argtypes=[wintypes.HANDLE]

# spoken name -> (process stems, Start menu names)
ALIASES={
    'chrome':(['chrome'],['google chrome']),'google chrome':(['chrome'],['google chrome']),
    'edge':(['msedge'],['microsoft edge']),'microsoft edge':(['msedge'],['microsoft edge']),
    'firefox':(['firefox'],['firefox']),'opera':(['opera'],['opera browser']),
    'vs code':(['code'],['visual studio code']),'vscode':(['code'],['visual studio code']),
    'visual studio code':(['code'],['visual studio code']),'code':(['code'],['visual studio code']),
    'cursor':(['cursor'],['cursor']),'word':(['winword'],['word']),'excel':(['excel'],['excel']),
    'powerpoint':(['powerpnt'],['powerpoint']),'outlook':(['outlook','olk'],['outlook']),
    'onenote':(['onenote'],['onenote']),'notepad':(['notepad'],['notepad']),
    'calculator':(['calculatorapp','calc'],['calculator']),'paint':(['mspaint'],['paint']),
    'file explorer':(['explorer'],['file explorer']),'explorer':(['explorer'],['file explorer']),
    'files':(['explorer'],['file explorer']),'settings':(['systemsettings'],['settings']),
    'task manager':(['taskmgr'],['task manager']),'terminal':(['windowsterminal'],['terminal']),
    'discord':(['discord'],['discord']),'notion':(['notion'],['notion']),'zoom':(['zoom'],['zoom workplace']),
    'teams':(['ms-teams','teams'],['microsoft teams']),'whatsapp':(['whatsapp'],['whatsapp']),
    'spotify':(['spotify'],['spotify']),'vlc':(['vlc'],['vlc media player']),'postman':(['postman'],['postman']),
    'github desktop':(['githubdesktop'],['github desktop']),'chatgpt':(['chatgpt'],['chatgpt']),
}


# Words people add to an app's name that are not part of it: "open the already open Chrome", "bring back my
# minimized Spotify", "open Chrome again".
_FILLER=re.compile(r'\b(?:the|my|already|existing|opened|open|running|minimi[sz]ed|same|again|back|previous|that|this)\b')


def _clean(name):
    name=re.sub(r'\s+',' ',re.sub(r'\.exe$','',name.strip().lower().rstrip('.!?').removeprefix('the ').removesuffix(' app').removesuffix(' application'))).strip()
    core=re.sub(r'\s+',' ',_FILLER.sub(' ',name)).strip()
    core=re.sub(r'\s+(?:app|application|window)$','',core)
    return core or name


def process_name(pid):
    handle=k.OpenProcess(0x1000,False,pid)
    if not handle:return ''
    try:
        buf=ctypes.create_unicode_buffer(2048);size=wintypes.DWORD(2048)
        if k.QueryFullProcessImageNameW(handle,0,buf,ctypes.byref(size)):return Path(buf.value).stem.lower()
    finally:k.CloseHandle(handle)
    return ''


def app_windows():
    """Visible, titled top-level app windows: [(hwnd, process stem, title)], front-most first."""
    rows=[];proto=ctypes.WINFUNCTYPE(wintypes.BOOL,wintypes.HWND,wintypes.LPARAM)
    own=os.getpid()
    def visit(hwnd,_):
        if not u.IsWindowVisible(hwnd) or u.GetWindow(hwnd,4):return True  # skip owned popups
        if u.GetWindowLongW(hwnd,-20)&0x80:return True  # tool windows (overlays)
        length=u.GetWindowTextLengthW(hwnd)
        if not length:return True
        title=ctypes.create_unicode_buffer(length+1);u.GetWindowTextW(hwnd,title,length+1)
        cls=ctypes.create_unicode_buffer(64);u.GetClassNameW(hwnd,cls,64)
        if cls.value in ('Progman','WorkerW','Shell_TrayWnd'):return True
        pid=wintypes.DWORD();u.GetWindowThreadProcessId(hwnd,ctypes.byref(pid))
        if pid.value==own:return True
        stem=process_name(pid.value)
        if stem=='explorer' and cls.value!='CabinetWClass':return True
        if stem in ('textinputhost','shellexperiencehost','searchhost','startmenuexperiencehost') or \
                title.value in ('Windows Input Experience','Program Manager'):return True
        if stem=='applicationframehost':  # Store apps: name from the title
            if any(stem2==title.value.lower() for _,stem2,_ in rows):return True
            stem=title.value.lower()
        rows.append((hwnd,stem,title.value))
        return True
    u.EnumWindows(proto(visit),0)
    return rows


def find_window(name):
    wanted=_clean(name)
    stems,_=ALIASES.get(wanted,([wanted.replace(' ','')],[]))
    windows=app_windows()
    for hwnd,stem,title in windows:
        if stem in stems or (stem==wanted) or (len(wanted)>3 and wanted in stem):return hwnd,title
    for hwnd,stem,title in windows:  # "close the YouTube window": the name is in its title
        if len(wanted)>3 and wanted in title.lower():return hwnd,title
    return None


def activate(hwnd):
    """Bring a window back to the front, restoring it if it is minimized. True when it is in front.
    Windows sometimes keeps a background process from taking the focus; then the window is still restored, and
    SwitchToThisWindow (what Alt+Tab uses) is tried before giving up."""
    fg=u.GetForegroundWindow()
    fg_thread=u.GetWindowThreadProcessId(fg,None);me=k.GetCurrentThreadId()
    attached=fg_thread and fg_thread!=me and u.AttachThreadInput(me,fg_thread,True)
    try:
        u.ShowWindow(hwnd,9 if u.IsIconic(hwnd) else 5)
        u.BringWindowToTop(hwnd);u.SetForegroundWindow(hwnd)
    finally:
        if attached:u.AttachThreadInput(me,fg_thread,False)
    if u.GetForegroundWindow()!=hwnd:
        u.SwitchToThisWindow(hwnd,True)
    return u.GetForegroundWindow()==hwnd


def start_menu_shortcuts():
    found={}
    for folder in (Path(os.environ.get('APPDATA',''))/'Microsoft/Windows/Start Menu/Programs',
                   Path(os.environ.get('ProgramData',''))/'Microsoft/Windows/Start Menu/Programs'):
        for shortcut in folder.glob('**/*.lnk'):
            found.setdefault(shortcut.stem.lower(),shortcut)
    return found


def installed_apps(limit=120):
    names=[name for name in start_menu_shortcuts() if not re.search(r'uninstall|readme|help|documentation|license|website|release notes',name)]
    return sorted(set(names))[:limit]


_NEVER=re.compile(r'uninstall|remove|readme|help|administrator|\(x86\)|manuals|docs|reset|recovery|registry|command prompt|powershell',re.I)


def find_shortcut(name):
    """A Start-menu shortcut for this app name. Uninstallers, admin tools and shells are never chosen."""
    wanted=_clean(name);shortcuts={stem:path for stem,path in start_menu_shortcuts().items() if not _NEVER.search(stem)}
    _,menu=ALIASES.get(wanted,([],[]))
    for candidate in [*menu,wanted]:
        if candidate in shortcuts:return shortcuts[candidate]
    words=[w for w in wanted.split() if len(w)>1]
    matches=[path for stem,path in shortcuts.items() if words and all(w in stem.split() for w in words)]
    return min(matches,key=lambda p:len(p.stem)) if matches else None


def search_term(name):
    """What to type into Windows search for a spoken app name ("vs code" -> "visual studio code")."""
    wanted=_clean(name)
    _,menu=ALIASES.get(wanted,([],[]))
    return menu[0] if menu else name.strip()


def open_app(name):
    """('switched', title) if a window of the app was brought to the front,
    ('launched', shortcut name) if it was started; None when the app is unknown here."""
    window=find_window(name)
    if window:  # running (minimized or not): bring that window back, never start a second copy
        activate(window[0]);return 'switched',window[1]
    shortcut=find_shortcut(name)
    if shortcut:
        os.startfile(str(shortcut));return 'launched',shortcut.stem
    return None


def desktop_context(max_windows=14):
    """Which apps have windows open, front-most first, for the planner. App names only:
    window titles can name private files and are never sent; the screenshot shows what is visible."""
    counts,minimized={},{}
    for hwnd,stem,_ in app_windows()[:max_windows]:
        counts[stem]=counts.get(stem,0)+1
        if u.IsIconic(hwnd):minimized[stem]=minimized.get(stem,0)+1
    def describe(stem,n):
        m=minimized.get(stem,0)
        if n==1:return f'{stem} (minimized)' if m else stem
        return f'{stem} ({n} windows' + (f', {m} minimized)' if m else ')')
    return ', '.join(describe(stem,n) for stem,n in counts.items())


def minimized_apps():
    """Apps whose windows are minimized right now (to the taskbar, even when it is hidden): [(hwnd, stem, title)]."""
    return [row for row in app_windows() if u.IsIconic(row[0])]
