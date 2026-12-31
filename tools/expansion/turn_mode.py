"""扩展装置寻路在转视角前只读检查当前 Windows 会话，不切换桌面或焦点。"""
import ctypes
import sys
import threading
from ctypes import wintypes
from functools import cache

from module.config.platform import get_control_backend
from utils.windows_session import _wts


class _SessionHeader(ctypes.Structure):
    # WTSINFOEXW 的开头。Data 包含 LARGE_INTEGER，按 8 字节对齐，只读取 Level 1 的前三个字段。
    _fields_ = [
        ("level", ctypes.c_uint32),
        ("_padding", ctypes.c_uint32),
        ("session_id", ctypes.c_uint32),
        ("state", ctypes.c_int32),
        ("flags", ctypes.c_int32),
    ]


def _session_unlocked():
    api = _wts()
    buffer = ctypes.c_void_p()
    size = wintypes.DWORD()
    # WTS_CURRENT_SESSION，WTSSessionInfoEx。远程桌面和桌面分身可能不在控制台会话。
    if not api.WTSQuerySessionInformationW(None, 0xFFFFFFFF, 25, ctypes.byref(buffer), ctypes.byref(size)):
        return False
    try:
        if not buffer.value or size.value < ctypes.sizeof(_SessionHeader):
            return False
        info = _SessionHeader.from_address(buffer.value)
        # 锁屏后连接状态仍可能是 WTSActive，还要核实 WTS_SESSIONSTATE_UNLOCK。
        return info.level == 1 and info.state == 0 and info.flags == 1
    finally:
        api.WTSFreeMemory(buffer)


@cache
def _user32():
    api = ctypes.WinDLL("user32")
    api.GetThreadDesktop.argtypes = (wintypes.DWORD,)
    api.GetThreadDesktop.restype = wintypes.HDESK
    api.GetUserObjectInformationW.argtypes = (
        wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD, wintypes.LPDWORD,
    )
    api.GetForegroundWindow.argtypes = ()
    api.GetForegroundWindow.restype = wintypes.HWND
    return api


def _desktop_ready():
    api = _user32()
    desktop = api.GetThreadDesktop(threading.get_native_id())
    receiving = wintypes.BOOL()
    # UOI_IO 判断当前线程所在桌面是否接收输入。安全桌面弹出时会话可能仍是解锁状态。
    return bool(desktop and api.GetUserObjectInformationW(
        desktop, 6, ctypes.byref(receiving), ctypes.sizeof(receiving), None,
    ) and receiving.value and api.GetForegroundWindow())


def can_turn() -> bool:
    """仅决定是否尝试转向。每次重查，实际输入仍由原后端保护。"""
    if sys.platform != "win32" or get_control_backend() != "local":
        return True
    try:
        return _session_unlocked() and _desktop_ready()
    except (OSError, AttributeError):
        return False
