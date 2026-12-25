"""Bound, semantic browser actions over Windows UI Automation."""
import asyncio
import ctypes
from ctypes import wintypes
import json
from pathlib import Path
import subprocess
import time

from freefall.commands import quote
from freefall.elements import ElementStore, parse_table


BRIDGE = Path(__file__).with_name('Starfall.BrowserControls.exe')
ROLES = {'button': {'AXButton'}, 'link': {'AXLink'}, 'checkbox': {'AXCheckBox'},
         'field': {'AXTextField','AXComboBox'}, 'box': {'AXTextField','AXComboBox'}}


def resolve_request(request, table):
    verb, label, role, value = request
    accepted = ROLES.get(role)
    if verb == 'fill':
        accepted = ROLES['field']
    matching = [n for n,e in table.elements.items() if
                e.get('title','').casefold() == label.casefold() and
                (accepted is None or e['role'] in accepted)]
    if len(matching) != 1:
        # More involved natural requests still go through Codex. For an
        # explicitly named control type, ask instead of guessing by pixels.
        if len(matching) > 1:
            raise ValueError(f'More than one visible control is named “{label}”. Identify the section or choose it yourself.')
        if role is not None or verb == 'fill':
            raise ValueError(f'No visible control named “{label}” matched. Check the active tab and its label.')
        return None
    n = matching[0]
    if table.elements[n].get('enabled') is False:
        raise ValueError(f'“{label}” is disabled on this page.')
    if verb == 'fill':
        return f'type #{n} {quote(value or "")}'
    return f'{"focus" if verb=="focus" else "press"} #{n}'


class BrowserBridge:
    def __init__(self):
        self.proc = None
        self.lock = asyncio.Lock()
        self.user = ctypes.windll.user32
        self.user.GetForegroundWindow.restype = wintypes.HWND
        self.user.GetWindowThreadProcessId.argtypes = [wintypes.HWND,ctypes.POINTER(wintypes.DWORD)]
        self.kernel = ctypes.windll.kernel32
        self.kernel.OpenProcess.restype = wintypes.HANDLE
        self.kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        self.cached = (None, None)

    def foreground(self):
        hwnd = self.user.GetForegroundWindow()
        pid = wintypes.DWORD()
        self.user.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        return hwnd, pid.value

    def is_browser(self, hwnd, pid):
        if not hwnd or not pid:
            return False
        key = hwnd, pid
        if self.cached[0] == key:
            return self.cached[1]
        handle = self.kernel.OpenProcess(0x1000, False, pid)
        name = None
        if handle:
            try:
                length = wintypes.DWORD(2048)
                buf = ctypes.create_unicode_buffer(length.value)
                if self.kernel.QueryFullProcessImageNameW(handle,0,buf,ctypes.byref(length)):
                    name = Path(buf.value).name.lower()
            finally:
                self.kernel.CloseHandle(handle)
        known = name in {'chrome.exe','msedge.exe'}
        self.cached = (key, known)
        return known

    async def _connect(self):
        if self.proc is None or self.proc.returncode is not None:
            self.proc = await asyncio.create_subprocess_exec(str(BRIDGE),
                stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL,creationflags=subprocess.CREATE_NO_WINDOW)

    async def warm(self):
        """Start the .NET helper without reading any window or retaining a target."""
        async with self.lock:
            try:await self._connect()
            except OSError:pass  # retry on demand and show the normal error then

    async def exchange(self, message, timeout=1.7):
        async with self.lock:
            try:await self._connect()
            except OSError:
                return {'ok':False,'error':'Browser accessibility helper is unavailable.'}
            try:
                async with asyncio.timeout(timeout):
                    self.proc.stdin.write((json.dumps(message)+'\n').encode())
                    await self.proc.stdin.drain()
                    return json.loads(await self.proc.stdout.readline())
            except asyncio.CancelledError:
                await self.close(kill=True)
                raise
            except (ValueError,OSError,TimeoutError):
                await self.close(kill=True)
                return {'ok':False,'error':'Browser accessibility timed out; check the page before retrying.'}

    async def frame(self, hwnd):
        """The window's own controls: tabs with their close buttons, New tab, Minimize / Maximize / Close."""
        response = await self.exchange({'op':'frame','hwnd':hwnd})
        return response if response.get('ok') else None

    async def focused(self):
        """The element with keyboard focus: name, role, control type, automation id."""
        response = await self.exchange({'op': 'focused', 'hwnd': 0})
        return response if response.get('ok') else None

    async def window(self, hwnd, limit=250, texts=15):
        """Any window's named controls (name, kind, rect, state) and short texts, in one cached UIA read.
        Starfall's own windows come back unavailable."""
        response = await self.exchange({'op': 'window', 'hwnd': hwnd or 0, 'limit': limit, 'texts': texts}, timeout=2.5)
        return response if response.get('ok') else None

    async def ocr(self, hwnd, scale=1):
        """The words on a window as the screen shows it, by Windows' own OCR: lines with word boxes, screen pixels."""
        response = await self.exchange({'op': 'ocr', 'hwnd': hwnd or 0, 'scale': scale}, timeout=3.0)
        return response if response.get('ok') else None

    async def close(self, *, kill=False):
        proc,self.proc = self.proc,None
        if proc is None or proc.returncode is not None:
            return
        try:
            if kill:
                proc.kill()
            else:
                proc.stdin.close()
            await asyncio.wait_for(proc.wait(),1)
        except (ProcessLookupError,TimeoutError):
            if proc.returncode is None:
                proc.kill()
                await proc.wait()


class BrowserElements(ElementStore):
    """Expose only the foreground page's named controls, in screenshot coordinates."""

    def __init__(self, bridge, ring, bound_pid=None):
        super().__init__()
        self.bridge = bridge
        self.ring = ring
        self.bound_pid = bound_pid
        self.window = None
        self.last_seq = -1
        self.latest_outcome = None
        self.unverified_actions = set()

    async def observe(self, frame):
        hwnd,pid = self.bridge.foreground()
        if (self.bound_pid and pid != self.bound_pid) or (
            'hwnd' in frame.meta and frame.meta['hwnd'] != hwnd
        ) or not self.bridge.is_browser(hwnd,pid):
            self.clear()
            self.window = None
            return None
        if frame.seq == self.last_seq and self.window == (hwnd,pid):
            return self.latest
        response = await self.bridge.exchange({'op':'snapshot','hwnd':hwnd})
        if not response.get('available') or self.bridge.foreground() != (hwnd,pid):
            self.clear()
            self.window = None
            return None
        display = frame.display
        if display is None:
            return None
        elements = []
        sx,sy = frame.width/display.width_pt, frame.height/display.height_pt
        for el in response['elements']:
            elements.append(dict(el,x=round((el['x']-display.x)*sx),y=round((el['y']-display.y)*sy),
                                 w=round(el['w']*sx),h=round(el['h']*sy)))
        table = parse_table(dict(table=response['table'],frame_seq=frame.seq,
                                 frame=[frame.width,frame.height],elements=elements,
                                 truncated=response.get('truncated',False)))
        self.window = (hwnd,pid)
        self.last_seq = frame.seq
        self.put(table)
        return table

    async def wait_for(self,seq,width,height,timeout=.3):
        # Only the planning loop publishes a new table. Background change
        # checks may read it but never replace the in-flight action's refs.
        table = self.for_frame(width,height)
        if table and time.monotonic()-table.t < 2 and self.bridge.foreground() == self.window:
            return table
        return None

    async def action(self, cmd):
        if self.latest is None or cmd.args['table'] != self.latest.table or not self.window:
            return {'ok':False,'error':'The browser target expired.'}
        if self.bridge.foreground() != self.window:
            return {'ok':False,'error':'The foreground browser window changed.'}
        op = {'el_press':'click','el_focus':'focus','el_type':'fill'}[cmd.verb]
        element=cmd.args['element']
        key=self.window,element.get('role'),element.get('title')
        if op=='click' and key in self.unverified_actions:
            return {'ok':False,'error':'That control was already activated. Check the page before trying again.'}
        response = await self.bridge.exchange(dict(op=op,hwnd=self.window[0],table=self.latest.table,
                                                    n=cmd.args['el'],text=cmd.args.get('text','')))
        if op=='click' and response.get('ok') and not response.get('verified'):
            self.unverified_actions.add(key)
        self.latest_outcome = response
        return response
