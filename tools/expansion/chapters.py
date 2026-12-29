"""寰宇蝗灾的章节条件。出战命途、觐见行迹和章节奖励是三种不同的进度。"""

import re
import unicodedata
from functools import lru_cache

import cv2
import numpy as np


# 已解锁的菱形不再显示条件。取自游戏内的锁定详情及
# https://wiki.biligame.com/sr/寰宇蝗灾 的章节收集奖励表。数值依次为行迹门槛、通关位面。
PROLOGUE = "完成「寰宇蝗灾：实验教学（其二）」"
REQUIREMENTS = {
    "存护I": (8, 2), "记忆I": (2, 2), "毁灭I": (3, 2), "欢愉I": (8, 2),
    "丰饶I": (5, 2), "巡猎I": (2, 3), "虚无I": (6, 1),
    "存护II": (13, 3), "记忆II": (7, 2), "毁灭II": (5, 1),
    "欢愉II": (10, 2), "丰饶II": (8, 3),
}
CHAPTERS = ("序", *REQUIREMENTS)
_POINTS = {
    "丰饶": (960, 291), "巡猎": (1159, 379), "毁灭": (1246, 578), "欢愉": (1159, 779),
    "存护": (761, 780), "记忆": (672, 578), "虚无": (761, 376),
}


def chapter_name(text):
    # 标题偶尔出现 IⅡ、ⅡI。先处理混合写法，不能把未知的 III 当成 I 或 II。
    text = re.sub(r"[\s「」【】『』·•]", "", text).removeprefix("收集章节")
    text = unicodedata.normalize("NFKC", text.replace("IⅡ", "Ⅱ").replace("ⅡI", "Ⅱ"))
    name = text.rstrip(".,;:。").replace("1", "I").replace("2", "II")
    return name if name in CHAPTERS else ""


def _point(frame, x, y):
    labels = frame.texts((x-18, y-15, x+19, y+16))
    if labels:
        if len(labels) == 1 and re.fullmatch(r"[0-9]|1[0-9]|20", labels[0].text):
            return int(labels[0].text)
        return None
    # 全屏 OCR 常漏掉圆内的小数字。只识别原图上的数字区域，缺失时保持未知。
    patch = frame.crop((x-17, y-15, x+17, y+15))
    if int(patch.max()) - int(patch.min()) < 45:
        return None
    from module.ocr import ocr

    lines = ocr.recognize_multi_lines(cv2.resize(patch, None, fx=3, fy=3), recognition_only=True)
    if lines and len(lines) == 1:
        text, confidence = lines[0][1]
        if confidence >= .90 and re.fullmatch(r"[0-9]|1[0-9]|20", text):
            return int(text)
    return None


def trail_points(frame):
    """只在行迹总览读取。任务树有相同的标签页，说明文字却在顶部。"""
    if not (frame.has("寰宇蝗灾", area=(30, 12, 460, 124))
            and frame.has("觐见行迹", "勤见行迹", "见行迹", area=(30, 50, 380, 198))
            and frame.has("行者之道", area=(70, 210, 270, 340))
            and frame.has("点亮", area=(480, 850, 1440, 955), contains=True)):
        return {}
    points = {}
    for path, (x, y) in _POINTS.items():
        if frame.has(path, area=(x-85, y-58, x+85, y+38)):
            value = _point(frame, x, y)
            if value is not None:
                points[path] = value
    return points


@lru_cache(maxsize=1)
def _padlocks():
    lock = np.zeros((64, 60), np.uint8)
    cv2.ellipse(lock, (30, 21), (11, 11), 0, 180, 360, 255, 5)
    for x in (19, 41):
        cv2.line(lock, (x, 21), (x, 29), 255, 5)
    cv2.rectangle(lock, (11, 27), (49, 56), 255, -1)
    cv2.line(lock, (30, 37), (30, 46), 0, 5)
    return tuple(cv2.resize(lock, None, fx=s, fy=s) for s in (.85, .93, 1, 1.08, 1.15))


def visible_locks(frame):
    """星图可以拖动，只认唯一章节名下方的锁，不按固定的星图坐标点击。"""
    labels = {}
    for label in frame.texts((75, 50, 1850, 815)):
        if (name := chapter_name(label.text)) in REQUIREMENTS:
            labels[name] = None if name in labels else label.point
    locks = {}
    for name, point in labels.items():
        if not point:
            continue
        x, y = point
        gray = cv2.cvtColor(frame.crop((x-64, y+114, x+64, y+264)), cv2.COLOR_RGB2GRAY)
        best = .69
        for pattern in _padlocks():
            scores = cv2.matchTemplate(gray, pattern, cv2.TM_CCOEFF_NORMED)
            _, value, _, (i, j) = cv2.minMaxLoc(scores)
            if value > best:
                best = value
                locks[name] = (x-64+i+pattern.shape[1]//2, y+114+j+pattern.shape[0]//2)
    return locks


def detail_close(frame):
    if (frame.has("？？？", "???", area=(735, 365, 970, 448))
            and frame.has("行迹中", "点数达到", area=(715, 430, 1670, 555), contains=True)
            and not frame.has("确认", "是否", "取消", "购买", contains=True)):
        return frame.find("点击空白处关闭", area=(740, 750, 1200, 890))
    return None


def requirement(frame, name):
    # 详情没有章节编号，必须由刚才核实过的菱形给出名称并与文案里的命途交叉检查。
    if name not in REQUIREMENTS or not detail_close(frame):
        return None
    rows = sorted((row.point[1], row.point[0], row.text) for row in frame.texts((715, 430, 1670, 555)))
    text = re.sub(r"[\s「」【】『』]", "", "".join(row[2] for row in rows))
    match = re.fullmatch(r"[觐勤]见行迹中(.{2})的点数达到([1-9]|1[0-9]|20)及以上时通关第([一二三])位面解锁[。.]?", text)
    if match and match[1] == name.rstrip("I"):
        return int(match[2]), "一二三".index(match[3]) + 1
    return None
