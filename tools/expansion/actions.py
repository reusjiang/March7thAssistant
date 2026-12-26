"""扩展装置的局内操作。所有输入均基于游戏窗口的 1920×1080 参考坐标。"""
import time

from module.automation import auto
from module.config import cfg
from tasks.weekly.unknowable_ui import Frame
from utils.pause import pause_ctl


class Intervention(RuntimeError):
    """未能安全推进时保留游戏进度。"""


_deadline = 0.
_ledger = None


def start_timer(seconds, ledger):
    global _deadline, _ledger
    _ledger = ledger
    _deadline = time.monotonic() + seconds


def check():
    pause_ctl.checkpoint()
    if time.monotonic() >= _deadline:
        raise Intervention("已到本轮时间上限，保留游戏画面，重新运行可接续。")


def sleep(seconds):
    until = time.monotonic() + seconds
    while time.monotonic() < until:
        check()
        time.sleep(min(.15, max(0, until - time.monotonic())))


def observe():
    check()
    if auto.take_screenshot() is False or auto.screenshot is None:
        raise Intervention("无法获取游戏画面，请检查游戏窗口。")
    frame = Frame.read(auto.screenshot.copy())
    if _ledger and not _ledger.account_matches(frame):
        raise Intervention("画面上的 UID 与指定账号不符，已停止操作。")
    return frame


def _send(action, *args, **kwargs):
    check()
    return action(*args, **kwargs) is not False


def click(x, y):
    if not (0 <= x < 1920 and 0 <= y < 1080):
        raise Intervention("目标在窗口以外，停止点击。")
    ox, oy = auto.screenshot_pos[:2]
    scale = auto.screenshot_scale_factor
    pt = ox + x * auto.screenshot.width / 1920 / scale, oy + y * auto.screenshot.height / 1080 / scale
    return _send(auto.click_element_with_pos, (pt, pt))


def drag(x1, y1, x2, y2):
    return _send(auto.drag_mouse, (x1/1920, y1/1080), (x2/1920, y2/1080),
                 duration=.75, take_screenshot=False)


def key(name):
    return hold(cfg.get_game_hotkey("hotkey_interact", "f") if name == "f" else name, .13)


def hold(name, seconds):
    return _send(auto.press_key, name, wait_time=seconds)


def attack():
    return _send(auto.press_mouse, wait_time=.08)


def turn_left():
    return _send(auto.input_handler.mouse_move_relative, -240, 0)
