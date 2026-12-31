"""只模拟 Windows 的只读会话、桌面和前台窗口查询。"""
import ctypes
import struct
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from tools.expansion import turn_mode


@pytest.fixture
def windows(monkeypatch):
    state = SimpleNamespace(level=1, connection=0, unlocked=1, size=20, receiving=1)

    def query(server, session, kind, buffer, size):
        assert (server, session, kind) == (None, 0xFFFFFFFF, 25)
        state.data = ctypes.create_string_buffer(struct.pack(
            "<I4xIii", state.level, 2, state.connection, state.unlocked,
        ))
        buffer._obj.value = ctypes.addressof(state.data)
        size._obj.value = state.size
        return True

    def desktop(handle, kind, output, length, needed):
        assert (handle, kind) == (123, 6)
        output._obj.value = state.receiving
        return True

    state.wts = SimpleNamespace(WTSQuerySessionInformationW=Mock(side_effect=query), WTSFreeMemory=Mock())
    state.user = SimpleNamespace(GetThreadDesktop=Mock(return_value=123),
                                 GetUserObjectInformationW=Mock(side_effect=desktop),
                                 GetForegroundWindow=Mock(return_value=456))
    monkeypatch.setattr(turn_mode, "sys", SimpleNamespace(platform="win32"))
    monkeypatch.setattr(turn_mode, "get_control_backend", lambda: "local")
    monkeypatch.setattr(turn_mode, "_wts", lambda: state.wts)
    monkeypatch.setattr(turn_mode, "_user32", lambda: state.user)
    return state


def test_lock_and_unlock_between_turns(windows):
    assert turn_mode.can_turn()
    windows.unlocked = 0
    assert not turn_mode.can_turn()
    windows.unlocked = 1
    assert turn_mode.can_turn()
    assert windows.wts.WTSFreeMemory.call_count == 3
    assert windows.user.GetForegroundWindow.call_count == 2


@pytest.mark.parametrize("field,value", [("connection", 4), ("unlocked", -1), ("level", 2), ("size", 19)])
def test_inactive_or_unverified_session_releases_buffer(windows, field, value):
    setattr(windows, field, value)
    assert not turn_mode.can_turn()
    windows.wts.WTSFreeMemory.assert_called_once()
    windows.user.GetThreadDesktop.assert_not_called()


def test_query_failure_never_requests_foreground(windows):
    windows.wts.WTSQuerySessionInformationW.side_effect = None
    windows.wts.WTSQuerySessionInformationW.return_value = False
    assert not turn_mode.can_turn()
    windows.wts.WTSQuerySessionInformationW.side_effect = OSError("access denied")
    assert not turn_mode.can_turn()
    windows.wts.WTSFreeMemory.assert_not_called()
    windows.user.GetThreadDesktop.assert_not_called()


def test_non_input_desktop_and_missing_foreground(windows):
    windows.receiving = 0
    assert not turn_mode.can_turn()
    windows.user.GetForegroundWindow.assert_not_called()
    windows.receiving = 1
    windows.user.GetForegroundWindow.return_value = 0
    assert not turn_mode.can_turn()
    windows.user.GetForegroundWindow.return_value = 456
    assert turn_mode.can_turn()
    windows.user.GetUserObjectInformationW.side_effect = OSError("desktop changed")
    assert not turn_mode.can_turn()


@pytest.mark.parametrize("platform,backend", [
    ("win32", "cloud"), ("win32", "adb"), ("darwin", "playcover"), ("linux", "local"),
])
def test_other_backends_keep_existing_behavior(monkeypatch, windows, platform, backend):
    monkeypatch.setattr(turn_mode.sys, "platform", platform)
    monkeypatch.setattr(turn_mode, "get_control_backend", lambda: backend)
    assert turn_mode.can_turn()
    windows.wts.WTSQuerySessionInformationW.assert_not_called()
    windows.user.GetThreadDesktop.assert_not_called()
