"""黄金与机械的折磨难度。每次只调整一个等级，下一帧核对变更。"""

import re

import cv2
import numpy as np

from .actions import Intervention, click
from .goals import GOLD, SWARM, _clean


def _read(frame, title, area, maximum):
    """数字有时与标题分框。仅接纳标题本身或同一行紧邻的数字。"""
    labels = sorted((*label.point, _clean(label.text)) for label in frame.texts(area))
    values = set()
    found = False
    for x, y, text in labels:
        if not text.startswith(title):
            continue
        found = True
        value = text[len(title):].lstrip(":+")
        if not value:
            adjacent = {t.lstrip(":+") for px, py, t in labels
                        if x < px < x + 145 and abs(y - py) <= 16 and re.fullmatch(r"\+?\d{1,2}", t)}
            values.update(int(s) for s in adjacent)
        elif re.fullmatch(r"\d{1,2}", value):
            values.add(int(value))
        else:
            raise Intervention(f"无法核实「{title}」的数值，已暂停调整难题。")
    if not found or len(values) > 1 or any(v > maximum for v in values):
        raise Intervention(f"未能确定「{title}」的等级，请检查黄金与机械的折磨难度面板。")
    return next(iter(values), None)


def _levels(frame):
    total = _read(frame, "难题等级", (490, 106, 1010, 204), 12)
    attrs = _read(frame, "属性难题", (270, 202, 680, 285), 6)
    extra = _read(frame, "追加难题", (270, 471, 680, 562), 6)
    # 画面可能只检测到红色的「难题等级」标题。两项均可读时直接相加。
    if attrs is None or extra is None:
        if total is None or (attrs is None and extra is None and total != 0):
            raise Intervention("没有读到两项难题等级，已停止调整。")
        attrs = total - (extra or 0) if attrs is None else attrs
        extra = total - attrs if extra is None else extra
    if not (0 <= attrs <= 6 and 0 <= extra <= 6) or total not in (None, attrs + extra):
        raise Intervention("属性难题、追加难题与总等级不符，已停止调整。")
    return attrs, extra


def _button(frame, index, increase):
    # 上下两栏分别是属性和追加难题。可操作的加减号呈红色，灰色按钮及边框不参与匹配。
    left, right = (800, 1030) if increase else (220, 410)
    y = (358, 742)[index]
    patch = frame.crop((left, y - 39, right, y + 39)).astype(np.int16)
    r, g, b = cv2.split(patch)
    red = ((r > 105) & (r > g + 40) & (r > b + 40)).astype(np.uint8)
    _, labels, stats, _ = cv2.connectedComponentsWithStats(red)
    matches = []
    for component, (x, top, width, height, _) in enumerate(stats[1:], 1):
        if not 15 <= width <= 31:
            continue
        if not ((15 <= height <= 31) if increase else (2 <= height <= 8)):
            continue
        shape = labels[top:top + height, x:x + width] == component
        if shape[height // 2].mean() < .8 or shape[:, width // 2].mean() < .8:
            continue
        if increase and not .15 <= shape.mean() <= .55:
            continue
        matches.append((int(left + x + width // 2), int(y - 39 + top + height // 2)))
    return matches[0] if len(matches) == 1 else None


def select_challenge(frame, goal) -> bool:
    """True 表示已操作或正在等回执。仅在本帧已核实目标时返回 False 以允许下载角色。"""
    target = goal["challenge"]
    if type(target) is not int or not 1 <= target <= 12:
        raise Intervention("黄金与机械的目标难题等级应为 1 至 12。")
    title = (30, 12, 460, 124)
    if (not frame.has(GOLD, area=title, contains=True)
            or frame.has(SWARM, "不可知域", "奖励一览", area=title, contains=True)
            or not frame.has("下载初始角色", area=(1050, 835, 1910, 1060))
            or not any(_clean(l.text) in ("难度V", "难度5", "难度五", "折磨难度")
                       for l in frame.texts((1120, 66, 1910, 205)))):
        raise Intervention("未确认黄金与机械的难度Ⅴ选择页面，已停止调整难题。")
    if frame.has("未解锁", "后解锁", "取消", "确认购买", "是否", "消耗星琼", "覆盖存档",
                 area=(185, 150, 1850, 984), contains=True):
        raise Intervention("难题尚未解锁或有其他提示，请检查当前页面后继续。")
    levels = _levels(frame)
    if pending := goal.get("_challenge_pending"):
        previous, expected, waits = pending
        if levels == previous and waits < 3:
            goal["_challenge_pending"] = previous, expected, waits + 1
            return True
        if levels != expected:
            raise Intervention(f"调整难题后未确认预期变化，已停止重复点击。目标为 {target} 级。")
        goal.pop("_challenge_pending")
    if sum(levels) == target:
        return False
    increase = sum(levels) < target
    delta = 1 if increase else -1
    # 优先均衡两栏。若某栏到达上限，只尝试另一个可用的按钮。
    for index in sorted((0, 1), key=levels.__getitem__, reverse=not increase):
        if not 0 <= levels[index] + delta <= 6:
            continue
        if point := _button(frame, index, increase):
            expected = list(levels)
            expected[index] += delta
            if click(*point) is False:
                raise Intervention("调整难题的点击未成功，已停止操作。")
            goal["_challenge_pending"] = levels, tuple(expected), 0
            return True
    raise Intervention(f"未找到可用的难题加减按钮。当前为 {sum(levels)} 级，目标为 {target} 级，请检查解锁状态。")
