import ctypes
from ctypes import wintypes

class Caps(ctypes.Structure):
    _fields_=[('mid',wintypes.WORD),('pid',wintypes.WORD),('version',wintypes.DWORD),
              ('name',wintypes.WCHAR*32),('formats',wintypes.DWORD),
              ('channels',wintypes.WORD),('reserved',wintypes.WORD)]

class OutCaps(ctypes.Structure):
    _fields_=[('mid',wintypes.WORD),('pid',wintypes.WORD),('version',wintypes.DWORD),
              ('name',wintypes.WCHAR*32),('formats',wintypes.DWORD),('channels',wintypes.WORD),
              ('reserved',wintypes.WORD),('support',wintypes.DWORD)]

WAVE_MAPPER=0xFFFFFFFF
DRVM_MAPPER_PREFERRED_GET=0x2015


def recording_devices():
    api=ctypes.windll.winmm
    rows=[]
    for index in range(api.waveInGetNumDevs()):
        caps=Caps()
        if api.waveInGetDevCapsW(index,ctypes.byref(caps),ctypes.sizeof(caps))==0:
            rows.append({'id':index,'name':caps.name})
    return rows


def _preferred(message,caps_call,caps_type):
    """The device Windows currently uses as default (WinMM's preferred device)."""
    api=ctypes.windll.winmm
    device=wintypes.DWORD(WAVE_MAPPER);flags=wintypes.DWORD()
    if message(WAVE_MAPPER,DRVM_MAPPER_PREFERRED_GET,ctypes.byref(device),ctypes.byref(flags))!=0:return ''
    caps=caps_type()
    if caps_call(device.value,ctypes.byref(caps),ctypes.sizeof(caps))!=0:return ''
    return caps.name


def default_input_name():
    api=ctypes.windll.winmm
    api.waveInMessage.argtypes=[wintypes.HANDLE,wintypes.UINT,ctypes.c_void_p,ctypes.c_void_p]
    return _preferred(api.waveInMessage,api.waveInGetDevCapsW,Caps)


def default_output_name():
    api=ctypes.windll.winmm
    api.waveOutMessage.argtypes=[wintypes.HANDLE,wintypes.UINT,ctypes.c_void_p,ctypes.c_void_p]
    return _preferred(api.waveOutMessage,api.waveOutGetDevCapsW,OutCaps)
