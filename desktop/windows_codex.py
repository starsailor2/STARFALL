"""Windows adaptation of upstream Freefall's Codex provider.

The upstream app-server protocol, tool restrictions, MCP shutdown, ephemeral
threads and read-only sandbox stay intact. Only POSIX executable discovery,
file ownership checks and child environment need a Windows implementation.
"""
import functools
import asyncio
import ctypes
from ctypes import wintypes
import os
from pathlib import Path
import subprocess

HERE = Path(__file__).resolve().parent


def candidates(home=None):
    roaming = Path(os.environ.get('APPDATA', Path.home() / 'AppData/Roaming'))
    local = Path(os.environ.get('LOCALAPPDATA', Path.home() / 'AppData/Local'))
    roots = [HERE / 'codex', roaming / 'npm/node_modules/@openai/codex',
             local / 'Programs/codex', Path.home() / '.local/bin',
             Path.home() / '.cargo/bin']
    out = []
    for root in roots:
        if root.exists():
            out.extend(str(p) for p in root.glob('**/codex.exe'))
    return list(dict.fromkeys(out))


@functools.lru_cache(maxsize=128)
def _acl_checked(path, modified_ns):
    """Inspect the native security descriptor; no policy-changing shell flags."""
    try:
        adv = ctypes.WinDLL('advapi32', use_last_error=True)
        kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        ptr = ctypes.c_void_p
        kernel.GetCurrentProcess.restype = wintypes.HANDLE
        kernel.LocalFree.argtypes = [ptr]
        kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        adv.OpenProcessToken.argtypes = [wintypes.HANDLE,wintypes.DWORD,ctypes.POINTER(wintypes.HANDLE)]
        adv.GetTokenInformation.argtypes = [wintypes.HANDLE,ctypes.c_int,ptr,wintypes.DWORD,ctypes.POINTER(wintypes.DWORD)]
        adv.ConvertSidToStringSidW.argtypes = [ptr,ctypes.POINTER(wintypes.LPWSTR)]
        adv.GetNamedSecurityInfoW.argtypes = [wintypes.LPWSTR,ctypes.c_int,wintypes.DWORD,
                                            ctypes.POINTER(ptr),ctypes.POINTER(ptr),ctypes.POINTER(ptr),
                                            ctypes.POINTER(ptr),ctypes.POINTER(ptr)]
        adv.GetAce.argtypes = [ptr,wintypes.DWORD,ctypes.POINTER(ptr)]
        def sid_string(sid):
            text = wintypes.LPWSTR()
            if not adv.ConvertSidToStringSidW(sid,ctypes.byref(text)):
                raise OSError('Cannot read security principal')
            try:return text.value
            finally:kernel.LocalFree(ctypes.cast(text,ptr))
        token = wintypes.HANDLE()
        if not adv.OpenProcessToken(kernel.GetCurrentProcess(),8,ctypes.byref(token)):
            return False
        try:
            n = wintypes.DWORD()
            adv.GetTokenInformation(token,1,None,0,ctypes.byref(n))
            info = ctypes.create_string_buffer(n.value)
            if not adv.GetTokenInformation(token,1,info,n,ctypes.byref(n)):
                return False
            own = sid_string(ptr.from_buffer(info).value)
        finally:kernel.CloseHandle(token)
        trusted = {own,'S-1-5-18','S-1-5-32-544','S-1-3-0',
                   'S-1-5-80-956008885-3418522649-1831038044-1853292631-2271478464'}
        owner,dacl,descriptor = ptr(),ptr(),ptr()
        code = adv.GetNamedSecurityInfoW(str(path),1,0x5,ctypes.byref(owner),None,
                                        ctypes.byref(dacl),None,ctypes.byref(descriptor))
        if code:return False
        try:
            if not dacl.value or sid_string(owner) not in trusted:return False
            # ACL header: BYTE revision, BYTE reserved, WORD size, WORD count.
            count = ctypes.c_ushort.from_address(dacl.value+4).value
            write_mask = 0x2|0x4|0x10|0x40|0x100|0x10000|0x40000|0x80000|0x10000000|0x40000000
            for i in range(count):
                ace = ptr()
                if not adv.GetAce(dacl,i,ctypes.byref(ace)):return False
                kind = ctypes.c_ubyte.from_address(ace.value).value
                flags = ctypes.c_ubyte.from_address(ace.value+1).value
                if flags & 0x8:continue  # inherit-only does not apply to this object
                if kind in (1,6,10,12):continue  # deny ACEs never grant writes
                mask = wintypes.DWORD.from_address(ace.value+4).value
                if mask & write_mask:
                    if kind != 0 or sid_string(ace.value+8) not in trusted:return False
            return True
        finally:kernel.LocalFree(descriptor)
    except (OSError, ValueError, ctypes.ArgumentError):
        return False


def safe_owner(path):
    try:
        p = Path(path).resolve(strict=True)
        return _acl_checked(str(p), p.stat().st_mtime_ns)
    except OSError:
        return False


def install():
    if os.name != 'nt':
        return
    from freefall.providers import chatgpt
    chatgpt.ownership_issue = lambda: None
    chatgpt._safe_owner = safe_owner
    chatgpt._candidate_dirs = lambda home: list(dict.fromkeys(
        str(Path(p).parent) for p in candidates(home)))
    chatgpt._SYSTEM_PATH = [str(Path(os.environ['SystemRoot']) / 'System32'),
                           os.environ['SystemRoot']]
    chatgpt._ENV_KEEP.update({
        'SystemRoot', 'SYSTEMROOT', 'WINDIR', 'USERPROFILE', 'APPDATA',
        'LOCALAPPDATA', 'TEMP', 'TMP', 'COMSPEC', 'PATHEXT', 'USERNAME',
        'HOMEDRIVE', 'HOMEPATH', 'NUMBER_OF_PROCESSORS', 'PROCESSOR_ARCHITECTURE'})
    original_find = chatgpt.find_codex

    def find(config=None, env=None, home=None):
        explicit = getattr(config, 'codex_bin', '') or os.environ.get('FREEFALL_CODEX_BIN')
        if explicit:
            return chatgpt.trusted_executable(explicit)
        for path in candidates(home):
            checked = chatgpt.trusted_executable(path)
            if checked:
                return checked
        return original_find(config, env, home)

    chatgpt.find_codex = find

    def windows_run(argv, timeout=15):
        try:
            return subprocess.run(argv,capture_output=True,text=True,timeout=timeout,
                check=False,stdin=subprocess.DEVNULL,env=chatgpt.child_env(argv[0]),
                cwd=str(Path.home()),creationflags=subprocess.CREATE_NO_WINDOW)
        except (OSError,subprocess.SubprocessError):
            return None
    original_launch = chatgpt.launch_argv
    chatgpt.launch_argv = lambda codex,run=None: original_launch(codex,run or windows_run)

    # Console children of pythonw otherwise flash a terminal during each task.
    class WindowsProcessTransport(chatgpt.ProcessTransport):
        async def start(self):
            try:
                self.proc = await asyncio.create_subprocess_exec(
                    *self.argv, cwd=self.cwd, env=self.env,
                    stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE, limit=32*1024*1024,
                    creationflags=subprocess.CREATE_NO_WINDOW)
            except OSError as exc:
                raise chatgpt.ProviderError(f'Could not start the Codex CLI ({exc.strerror or exc})') from exc
            chatgpt._LIVE_PIDS.add(self.proc.pid)
            self._err_task = asyncio.create_task(self._drain_stderr())

    chatgpt.ProcessTransport = WindowsProcessTransport
