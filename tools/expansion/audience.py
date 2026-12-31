"""寰宇蝗灾觐见装置的定位和短程寻路。快速帧只决定转向、行走和停车。"""
from functools import lru_cache

import cv2
import numpy as np

from module.config import cfg
from module.config.platform import get_control_backend
from module.logger import log
from . import turn_mode
from .actions import Intervention, hold, sleep, turn, visual_frame


CENTER = 960
TOLERANCE = 65
KEYCAP = (1030, 540, 1140, 690)


@lru_cache(maxsize=1)
def _templates():
    # 柱身的两条光带和下端的亮尖。只描述轮廓，不依赖正反面的具体花纹。
    y, x = np.mgrid[0:64, -16:17]
    side = .78 * np.exp(-((abs(x) - 8.7) / 3.4)**2) * np.clip(np.minimum(y, 61-y) / 10, 0, 1)
    tip = np.clip(1 - (abs(x) + abs(56-y)) / 8, 0, 1)
    shape = np.uint8(np.maximum(side, tip) * 255)
    return tuple(cv2.resize(shape, (round(h*.52), h), interpolation=cv2.INTER_AREA)
                 for h in (18, 22, 26, 31, 37, 44, 52, 62, 74, 88, 105, 125))


def locate(frame):
    """返回 1920×1080 下的横坐标。仅供靠近，不能作为交互依据。"""
    rgb = cv2.resize(frame.crop((0, 180, 1680, 828)), (560, 216), interpolation=cv2.INTER_AREA)
    r, g, b = cv2.split(rgb)
    glow = cv2.subtract(b, cv2.max(r, g))
    return _glowing_device(rgb, glow)


def _glowing_device(rgb, glow, *, backlit=False):
    best, marker = (.57 if backlit else .60), None
    for template in _templates():
        h, w = template.shape
        if backlit and not 26 <= h <= 74:
            continue
        _, score, _, (x, y) = cv2.minMaxLoc(cv2.matchTemplate(glow, template, cv2.TM_CCOEFF_NORMED))
        if score < best:
            continue
        # 排除恢复罐、门框和布景灯。装置上半部亮，下半部暗，底端有蓝紫色光点。
        body = rgb[y:y+h, x+round(.32*w):x+round(.68*w)]
        upper = body[h//12:h//2].mean()
        lower = body[round(.56*h):round(.8*h)].mean()
        if upper < 90 or lower >= 100 or upper - lower < 40:
            continue
        patch = glow[y:y+h, x:x+w]
        band = patch[h//6:h*5//6]
        sides = np.hstack((band[:, w//6:w//3], band[:, w*2//3:w*5//6]))
        if backlit:
            # 金色屏障使侧光偏红，须另外看到周围的暖色和底端集中的蓝紫尖。
            r, g, b = rgb[y:y+h, max(0, x-w):x+2*w].astype(np.int16).transpose(2, 0, 1)
            if ((r > 145) & (r-g > 22) & (r-b > 40)).mean() < .07 or upper - lower < 50:
                continue
            if patch[h*4//5:, w//3:w*2//3].mean() < 35:
                continue
        if sides.mean() >= 38 and patch[h*4//5:, w//3:w*2//3].mean() >= 20:
            best, marker = score, (x + w//2) * 3
    return marker


def _backlit_device(frame):
    """雪地精英区的装置紧挨金色屏障，蓝红差值不足时用蓝绿差值复查。"""
    rgb = cv2.resize(frame.crop((0, 180, 1680, 828)), (560, 216), interpolation=cv2.INTER_AREA)
    return _glowing_device(rgb, cv2.subtract(rgb[:, :, 2], rgb[:, :, 1]), backlit=True)


def _sealed_device(frame):
    """战斗尚未清完时，金色封条横穿紫色柱身。仅用于引路，不能作为交互依据。"""
    r, g, b = frame.crop((0, 240, 1680, 625)).astype(np.int16).transpose(2, 0, 1)
    gold = (r > 190) & (g > 123) & (g - b > 43) & (r - b > 78)
    # 远处柱身中央的白光会把封条分成两段，实机中间最多缺 6 个像素。
    bars = cv2.morphologyEx(gold.astype(np.uint8), cv2.MORPH_CLOSE, np.ones((1, 7), np.uint8))
    violet = (b > 98) & (b - r > 35) & (b - g > 48)
    candidates = []
    for x, y, w, h, area in cv2.connectedComponentsWithStats(bars)[2][1:]:
        # 避开屏障上的金线、布景灯和角色特效，必须在横条中央上下同时看到紫色。
        if not (32 <= w <= 165 and 2 <= h <= 16 and 6 <= w/h <= 24 and area >= .5*w*h):
            continue
        cx, cy = x + w//2, y + h//2
        if cy < w//2 or cy + w//2 > violet.shape[0]:
            continue
        core = violet[:, cx-w//6:cx+w//6]
        if core[cy-w//2:y].mean() > .12 and core[y+h:cy+w//2].mean() > .22:
            candidates.append(int(cx))
    return candidates[0] if len(candidates) == 1 else None


def prompt(frame, key):
    return bool(frame.interaction_ready or frame.has(key.upper(), area=KEYCAP)
                or frame.match(f"./assets/images/share/base/key_prompts/{key}.png", KEYCAP, .88)
                or key == "f" and (
                    frame.match("./assets/images/share/unknowable/interact.png", (1020, 550, 1150, 700), .86)
                    or frame.match("./assets/images/screen/divergent_universe/f.png", (1050, 560, 1135, 665), .9)))


def _hud(frame):
    # 只比较固定位置的“状态效果”白色字形，不比较转向时变化的背景。
    return frame.crop((1765, 231, 1855, 256)).min(axis=2) > 195


class Navigator:
    """每次从已核实的区域帧开始。退出后交给主循环重新核对账号、区域及交互名称。"""

    def __init__(self, frame, interact):
        self.interact = interact
        self.hud = _hud(frame)
        self.cloud = get_control_backend(cfg) == "cloud"
        self.combat_room = frame.has("战斗", area=(0, 0, 460, 70), contains=True)
        self.elite_room = frame.has("精英", area=(0, 0, 460, 70), contains=True)

    def target(self, frame):
        marker = locate(frame)
        if marker is None and self.combat_room:
            return _sealed_device(frame)
        if marker is None and self.elite_room:
            return _backlit_device(frame)
        return marker

    def _next(self):
        if not turn_mode.can_turn():
            return None
        frame = visual_frame()
        if prompt(frame, self.interact):
            log.info("发现交互提示，已停止移动，等待核对名称。")
            return None
        if frame.battle or frame.target_locked:
            return None
        current = _hud(frame)
        if (self.hud & current).sum() < .75 * (self.hud | current).sum():
            return None
        return frame

    def _rotate(self, dx):
        if not turn(dx):
            raise Intervention("转向未执行，已停止寻找出口。")
        sleep(.12)
        return self._next()

    def scan(self, count):
        """转动一小段后复查画面。命中时留在当前视角，交给下一张完整帧确认。"""
        for step in range(1, count + 1):
            frame = self._rotate(-240)
            if frame is None:
                return step
            marker = self.target(frame)
            if marker is not None:
                log.info(f"转向扫描发现觐见装置，横坐标 {marker}。")
                return step
        return count

    def approach(self, marker, previous_turn=None):
        """最多校正四次、累计前进 1.5 秒。轮廓丢失时返回最后一次转向，供下一次文字定位校正。"""
        log.info(f"对准觐见装置，起始横坐标 {marker}。")
        for _ in range(4):
            offset = marker - CENTER
            if abs(offset) <= TOLERANCE:
                break
            # 首次保守转向。仍在同侧且只缩短了不到一半时，根据实际位移估计下一次转幅。
            gain = .42
            if previous_turn and not self.cloud:
                before, moved = previous_turn
                if .5 < offset / before < 1:
                    gain = min(.9, .82 * moved / (before - offset))
            dx = round(max(-240, min(240, offset * gain)))
            frame = self._rotate(dx)
            if frame is None:
                return
            marker = self.target(frame)
            previous_turn = (offset, dx)
            if marker is None:
                return previous_turn
            if abs(marker - CENTER) >= abs(offset):
                return
        if abs(marker - CENTER) > TOLERANCE:
            return
        # 先试走一小步，下一帧仍能对准时再加长步幅，减少反复起停。
        # 云端画面有额外延迟，保留原来的短步和等待。
        steps = (.15,) * 10 if self.cloud else (.15, .45, .45, .45)
        for seconds in steps:
            if not hold("w", seconds):
                raise Intervention("未能向觐见装置前进，已停止寻路。")
            if self.cloud:
                sleep(.2)
            frame = self._next()
            if frame is None:
                return
            marker = self.target(frame)
            if marker is None or abs(marker - CENTER) > TOLERANCE:
                return


def navigator(frame, interact):
    """缺少稳定的探索界面参照时，保留每次操作后完整 OCR 的路径。"""
    if (frame.ocr_read and frame.has("状态效果", area=(1610, 150, 1910, 315), contains=True)
            and 120 <= _hud(frame).sum() <= 1000):
        return Navigator(frame, interact)
    return None
