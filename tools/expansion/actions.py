"""扩展装置的局内操作。所有输入均基于游戏窗口的 1920×1080 参考坐标。"""
import time

from module.automation import auto
from module.automation.input_base import InputInterrupted
from module.config import cfg
from module.logger import log
from tasks.weekly.unknowable_ui import Frame
from utils.pause import pause_ctl
from . import turn_mode
from .goals import SWARM


class Intervention(RuntimeError):
    """未能安全推进时保留游戏进度。"""


class TurnUnavailable(Intervention):
    """从观察到转向之间桌面已变化，后台寻路必须等下一张完整帧。"""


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


def _capture():
    check()
    if auto.take_screenshot() is False or auto.screenshot is None:
        raise Intervention("无法获取游戏画面，请检查游戏窗口。")
    return auto.screenshot.copy()


def visual_frame():
    """短步移动和转向之间只看图像，不用于点击或确认交互。"""
    return Frame(_capture(), ocr_read=False)


def observe():
    frame = Frame.read(_capture())
    if not _ledger or _ledger.account_matches(frame):
        return frame
    if _ledger.mode == SWARM:
        # 首领战特效期间偶有单帧误读。复核期间不发出输入，不沿用有冲突的旧画面。
        log.warning("账号识别不一致，暂停操作并重新核对两次。")
        for _ in range(2):
            sleep(.35)
            frame = Frame.read(_capture())
            if not _ledger.account_matches(frame, require_visible=True):
                break
        else:
            log.info("已连续两次核实指定账号，继续寰宇蝗灾。")
            return frame
    raise Intervention("画面上的 UID 未能核实为指定账号，已停止操作。")


def _check_desktop():
    if not turn_mode.can_turn():
        if getattr(auto.input_handler, "is_background", False):
            raise TurnUnavailable("前台转向暂不可用，重新确认当前位置。")
        raise Intervention("无法确认交互桌面且未启用后台操作，请解锁后继续。")


def _send(action, *args, **kwargs):
    check()
    if not getattr(auto.input_handler, "is_background", False):
        _check_desktop()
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


def turn(dx):
    from module.config.platform import get_control_backend

    # 快速扫描会连续转向，暂停恢复后也必须重新核实，不能沿用首帧状态。
    check()
    _check_desktop()
    if get_control_backend(cfg) == "local" and not auto.input_handler.is_background:
        # 本地前台输入后端没有相对位移接口，沿用不可知域的窗口切换和转向方式。
        import ctypes
        from module.game import get_game_controller

        if get_game_controller().switch_to_game(force=True) is False:
            raise Intervention("未能切回游戏窗口，停止转向。")
        return _send(ctypes.windll.user32.mouse_event, 0x0001, dx, 0, 0, 0)
    try:
        moved = auto.input_handler.mouse_move_relative(dx, 0)
    except InputInterrupted as exc:
        # 仅处理后台明确取消、且复查确认已失去前台的情形，其他输入异常照常上报。
        if str(exc) == "无法安全切换游戏到前台，转视角已取消":
            _check_desktop()
        raise
    if moved is False:
        _check_desktop()
    return moved is not False


def turn_left():
    return turn(-240)
