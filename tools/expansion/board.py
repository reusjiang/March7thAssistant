"""扩展装置的棋盘。按可用六边形外框寻路，选格和确认分别识别。"""

from functools import lru_cache
import re

import cv2
import numpy as np

from .actions import Intervention, click
from .goals import GOLD, SWARM

PHASE = (450, 35, 1450, 190)
SELECTION = (1250, 750, 1910, 965)
BUTTON = (1300, 865, 1900, 1060)
DESTINATION = (1500, 850, 1890, 952)
SAFE_ROOM = re.compile(
    r"(?:当前选中[:：]?)?(?:区域[-·:：]?)?"
    r"(?:战斗|精英|首领|事件|遭遇|奖励|休整|交易|空白|自我认知|虫群)"
    r"(?:[·•-](?:异常|虫群))?(?:区域)?(?:[（(][^()（）]+[）)])?"
)


def _destination(frame):
    """只读右下角选中的区域名，骰面说明文字和被动效果都不算目标。"""
    labels = [row.text for row in frame.texts(DESTINATION)]
    if "冒险" in "".join(labels):
        return "冒险"
    names = {text for text in labels if SAFE_ROOM.fullmatch(text)}
    return next(iter(names)) if len(names) == 1 else ""


@lru_cache(maxsize=4)
def _outline(radius):
    """尖顶六边形的半宽约为半高的 0.866。"""
    w, h = round(radius * .866), radius // 2
    ring = np.zeros((2 * radius + 1, 2 * w + 1), np.uint8)
    vertices = [(w, 0), (2*w, h), (2*w, radius+h), (w, 2*radius), (0, radius+h), (0, h)]
    cv2.polylines(ring, [np.array(vertices)], True, 1)
    return ring


def _hexagons(mask, radius):
    ring = _outline(radius)
    # 只检测外轮廓。局内头像、区域图案或扑满信标均可能干扰内部颜色。
    mask = cv2.dilate(mask.astype(np.uint8), np.ones((5, 5), np.uint8))
    score = cv2.matchTemplate(mask, ring, cv2.TM_CCORR) / float(ring.sum())
    count, _, _, centers = cv2.connectedComponentsWithStats((score > .78).astype(np.uint8))
    return [(round(x) + ring.shape[1]//2, round(y) + radius) for x, y in centers[1:count]]


def _cells(frame):
    left, top = 590, 128
    r, g, b = frame.crop((left, top, 1850, 840)).astype(np.int16).transpose(2, 0, 1)
    gold = (r > 185) & (g > 135) & (r > b+25) & (g > b+5)
    light = (r > 160) & (g > 140) & (b > 210) & (b >= r-6)
    if frame.has("选择生效目标", "选择效果目标", "选择目标区域", area=PHASE):
        light |= (g > 180) & (b > 205) & (b > r+35)
    for radius in (45, 56):
        current = _hexagons(gold, radius)
        if len(current) != 1:
            continue
        x, y = current[0]
        moves = [(cx+left, cy+top) for cx, cy in _hexagons(light, radius)
                 if (cx-x)**2 + (cy-y)**2 > (1.6*radius)**2]
        if moves:
            return (x+left, y+top), moves
    return None, []


def _kind(frame, x, y):
    """用图标主色和轮廓区别眼睛、天平、剑、问号及金色宝箱等。"""
    icon = frame.crop((x-24, y-24, x+24, y+24))
    hsv = cv2.cvtColor(icon, cv2.COLOR_RGB2HSV)
    hue, sat, _ = np.median(hsv[hsv[:, :, 2] >= np.percentile(hsv[:, :, 2], 80)], axis=0)
    red, green, blue = icon.astype(np.int16).transpose(2, 0, 1)
    # 首领底纹是暗红偏紫，蓝通道比绿通道高。金色宝箱也含大量红色，只比较红蓝会误判。
    if np.count_nonzero((red > blue+10) & (red > green+20) & (blue > green+5)) > 480:
        return "首领"
    if 72 <= hue < 90 and sat > 55:
        return "自我认知"
    if 90 <= hue < 115 and sat > 40:
        return "交易" if sat > 88 else "休整"
    if 8 <= hue <= 33 and sat > 30:
        # 宝箱的盖和底是两条宽横线，六边形定位偏差几像素不影响识别。
        metal = (red > 145) & (red > green+5) & (green > blue+10)
        widths = metal.sum(axis=1)
        bars = np.where(widths >= 30)[0]
        # 手柄按钮的孔也会把宽横线分开，但不会像宝箱的接缝那样横贯整个图标。
        chest = (len(bars) >= 4 and np.ptp(bars) >= 15
                 and np.count_nonzero(widths[bars[0]:bars[-1]] <= 15) >= 2)
        return "奖励" if chest else "冒险"
    if 130 <= hue <= 155 and sat > 60:
        return "虫群"
    lit = np.min(icon, axis=2) > 135
    if lit[10:38, 19:29].sum() > 155 and lit[:, :8].sum() < 30:
        return "战斗"
    if lit[10:38, :9].sum() < 30 and 65 < lit[10:38, 18:30].sum() < 175:
        return "事件"
    return ""


def _recommendation(frame, area):
    """绿色「推荐」段在当前数值左边返回 -1，右边返回 1，已在区间内返回 0。"""
    hsv = cv2.cvtColor(frame.crop(area), cv2.COLOR_RGB2HSV)
    # 当前值在认知条上方的六边形中。OCR 常漏掉负号和单个数字。
    markers = cv2.inRange(hsv, (43, 40, 145), (93, 255, 255))
    stats = cv2.connectedComponentsWithStats(markers)[2][1:]
    for x, y, w, h, _ in stats:
        if not (38 <= w <= 100 and 21 <= h <= 53):
            continue
        # 推荐区间的色条位于数值牌下方，不能把色条下的「推荐」文字框当成数值牌。
        bars = cv2.inRange(hsv[y+h-3:y+h+15], (42, 40, 165), (72, 255, 255))
        segments = cv2.connectedComponentsWithStats(bars)[2][1:]
        for left, _, width, height, _ in segments:
            if width >= 24 and height >= 4:
                pos = x + w//2
                return -1 if pos > left+width else 1 if pos < left else 0
    return None


@lru_cache(maxsize=1)
def _trotter_icons():
    # 两种扑满信标形状相同，颜色不同。只比对右下角小六边形里的白色轮廓。
    mark = np.zeros((28, 28), np.uint8)
    cv2.fillPoly(mark, [np.int32([(3, 6), (7, 5), (17, 2), (24, 2), (19, 10), (12, 7), (6, 6)]),
                        np.int32([(3, 7), (13, 11), (19, 16), (22, 15), (21, 12), (25, 14),
                                  (22, 24), (19, 22), (10, 22), (8, 24), (5, 18)])], 255)
    return tuple(cv2.resize(mark, None, fx=s, fy=s) for s in (.85, 1, 1.15, 1.3))


def _trotter(frame, point):
    x, y = point
    patch = frame.crop((x+6, y-4, x+52, y+43))
    gray = cv2.cvtColor(patch, cv2.COLOR_RGB2GRAY)
    for icon in _trotter_icons():
        _, score, _, (left, top) = cv2.minMaxLoc(cv2.matchTemplate(gray, icon, cv2.TM_CCOEFF_NORMED))
        if score < .74:
            continue
        # 只在扑满轮廓内分辨青色和金色，避免把格子的高亮边框当作信标。
        h, w = icon.shape
        r, g, b = patch[top:top+h, left:left+w][icon > 128].astype(np.int16).T
        if np.mean((b > r+32) & (g > r+24) & (g > 96)) > .45:
            return "祝福扑满"
        if np.mean((r > b+15) & (g > b+6) & (r > 111)) > .45:
            return "奇物扑满"
        return "扑满"
    return ""


def _combat_tile(frame, point, kind):
    """「阅读星球的赎罪史」只认战斗、战斗·虫群和精英。用于排序，仍需复核移动预览。"""
    if kind in ("战斗", "精英", "战斗·虫群"):
        return True
    if kind not in ("", "虫群"):
        return False
    x, y = point
    r, g, b = frame.crop((x-24, y-24, x+24, y+24)).transpose(2, 0, 1)
    if kind == "虫群":
        # 同为紫色，虫首的上半部是实心的，事件的问号中空。
        purple = (r > 150) & (g > 70) & (b > 155)
        return np.count_nonzero(purple[9:26, 13:34]) >= 245
    # 交叉双剑比单剑和问号宽，剑刃下半部的两侧留空。
    white = (r > 140) & (g > 135) & (b > 155)
    return (white.sum() >= 660 and white[8:42, 9:39].sum() >= 450
            and white[24:38, :8].sum() < 30 and white[24:38, -8:].sum() < 30)


def _cell_pitch(current, kinds):
    cx, cy = current
    distance = min((np.hypot(x-cx, y-cy) for x, y in kinds), default=0)
    # 两种缩放下相邻格的中心距约为 95 或 114。传送目标太远时只判断眼前这一格。
    return 114 if 108 <= distance <= 120 else 95 if 89 <= distance <= 101 else 0


def _next_cells(x, y, pitch):
    if pitch:
        dy = round(.866 * pitch)
        for pt in ((x+pitch, y), (x+pitch//2, y-dy), (x+pitch//2, y+dy)):
            if 590 <= pt[0] <= 1850 and 128 <= pt[1] <= 840:
                yield pt


def _combat_run(frame, current, kinds):
    """预估连续三场的走法。后续格只用于排序，每次实际移动都另读高亮和预览。"""
    pitch = _cell_pitch(current, kinds)

    @lru_cache(maxsize=None)
    def count(x, y, left):
        if not (590 <= x <= 1850 and 128 <= y <= 840):
            return 0
        kind = kinds[x, y] if (x, y) in kinds else _kind(frame, x, y)
        if not _combat_tile(frame, (x, y), kind):
            return 0
        if left == 1 or not pitch:
            return 1
        return 1 + max((count(*pt, left-1) for pt in _next_cells(x, y, pitch)), default=0)

    return {pt: count(*pt, 3) for pt in kinds}


def _branches(frame, current, kinds, target):
    """同类岔路优先走向下一步可见的目标。巡猎信标会移动，只作参考。"""
    if "扑满" not in target and "交易" not in target:
        return {}
    pitch = _cell_pitch(current, kinds)
    repeated = {k for k in set(kinds.values()) - {"冒险", ""} if list(kinds.values()).count(k) >= 2}
    scores = {}
    for pt, kind in kinds.items():
        if kind not in repeated:
            continue
        for next_pt in _next_cells(*pt, pitch):
            if any(abs(x-next_pt[0]) <= 6 and abs(y-next_pt[1]) <= 6 for x, y in kinds):
                continue
            tile = _kind(frame, *next_pt)
            if tile != "冒险" and (("交易" in target and tile == "交易")
                                 or ("扑满" in target and _trotter(frame, next_pt))):
                scores[pt] = 60
                break
    return scores


def _score(frame, point, goal, direction, kind=None):
    x, y = point
    if kind is None:
        kind = _kind(frame, x, y)
    target = goal.get("target", "") + goal.get("die", "")
    # 移动时左边的格子会塌陷。相同收益优先直行，留出倒计时给后续位面。
    value = x - abs(y-500) * .15
    if kind and kind in target and kind != "自我认知":
        value += 260
    if "图鉴" in target and kind in ("事件", "奖励", "虫群"):
        value += 150
    if kind == "自我认知":
        value += 650 if direction else -350
    if kind == "首领":
        value += 500
    if kind == "奖励":
        value += 72
    if kind == "交易" and kind not in target:
        # 没有专项任务时，优先从相邻的战斗和事件获得祝福。
        value -= 110
    if kind == "战斗" and goal.get("path") == "毁灭":
        value += 60
    return value


def _movement(frame, mode, goal):
    """先筛图标，再核实预览。选中后金框会移到目标格，不能用它重新推算前方。"""
    target = goal.get("target", "") if mode == SWARM else ""
    confirm = frame.find("确认移动", "确定移动", area=BUTTON)
    preview = confirm and not frame.has("当前所在区域", "未选择", area=SELECTION)
    if preview:
        name = _destination(frame)
        if name and name != "冒险":
            goal.pop("_alternatives", None)
            goal.pop("_blocked_moves", None)
            sent = click(*confirm.point)
            if sent and "扑满" in target:
                # 仅作本位面寻路偏好，任务完成与否由游戏结算页判定。
                for beacon in ("祝福扑满", "奇物扑满"):
                    if beacon in name:
                        goal["_last_trotter"] = beacon
            return sent
        if not name:
            # 转场或漏字时等下一帧，不以按钮亮起代替目的地识别。
            return False

    current, moves = _cells(frame)
    if not current:
        return False
    if preview:
        # 只试上一次的备选格，且它必须仍然高亮。排除原出发格及已经试过的格子。
        options = [pt for pt in goal.get("_alternatives", ())
                   if any(abs(x-pt[0]) <= 6 and abs(y-pt[1]) <= 6 for x, y in moves)
                   and _kind(frame, *pt) != "冒险"]
    else:
        forward = [pt for pt in moves if pt[0] > current[0]+20]
        if not forward:
            return False
        direction = _recommendation(frame, (680, 105, 1825, 285)) if mode == GOLD else None
        kinds = {pt: _kind(frame, *pt) for pt in forward}
        # 未知图标只允许点开预览，确认时必须读出明确的非冒险区域名。
        beacons = {}
        if "扑满" in target:
            last = goal.get("_last_trotter")
            for pt in forward:
                if beacon := _trotter(frame, pt):
                    beacons[pt] = 2 if last and beacon not in (last, "扑满") else 1
        streak = _combat_run(frame, current, kinds) if "阅读星球的赎罪史" in target else {}
        branches = {} if beacons else _branches(frame, current, kinds, target)
        options = sorted((pt for pt in forward if kinds[pt] != "冒险"),
                         key=lambda pt: (streak.get(pt, 0), -pt[0] if streak.get(pt) else 0,
                                         beacons.get(pt, 0), bool(kinds[pt]),
                                         _score(frame, pt, goal, direction, kinds[pt]) + branches.get(pt, 0)),
                         reverse=True)
    if not options:
        goal["_blocked_moves"] = goal.get("_blocked_moves", 0) + 1
        if goal["_blocked_moves"] >= 3:
            raise Intervention("未找到可绕开冒险区的路线，已停在棋盘，未确认移动。")
        return False
    if not click(*options[0]):
        return False
    goal.pop("_blocked_moves", None)
    goal["_alternatives"] = options[1:]
    return True


def _cognition(frame, goal):
    # 只在事件右栏出现明确的认知值增减选项时处理，避免误选普通事件。
    options = {}
    for label in frame.texts((1210, 115, 1910, 1000)):
        match = re.search(r"(?:认知值|自我认知)[」】值:：]*(提升|提高|增加|上升|降低|减少|下降|[+＋−－-])(?=\d)", label.text)
        if match:
            options[1 if match[1] in ("提升", "提高", "增加", "上升", "+", "＋") else -1] = label
    if len(options) != 2:
        return False
    confirm = frame.find("确认", "确定", area=(1280, 140, 1910, 1040))
    direction = _recommendation(frame, (140, 650, 1130, 975))
    if direction is None:
        # 已错过前置秘闻时，本位面可能没有绿色推荐，只有青色刻度和已解锁标记。
        # 核实数值牌和分段刻度。预览会加粗所选区间，并使数值牌与刻度连在一起。
        hsv = cv2.cvtColor(frame.crop((345, 820, 945, 905)), cv2.COLOR_RGB2HSV)
        teal = cv2.inRange(hsv, (73, 55, 130), (97, 255, 255))
        shapes = cv2.connectedComponentsWithStats(teal)[2][1:]
        markers = [x+w//2 for x, y, w, h, _ in shapes if 40 <= w <= 75 and 21 <= h <= 45 and y < 35]
        lines = [x+w//2 for x, y, w, h, _ in shapes if 4 <= h <= 14 and w >= 19 and 48 <= y <= 64]
        if confirm and len(lines) >= 3 and max(lines)-min(lines) > 140:
            goal.pop("cognition_choice", None)
            return click(*confirm.point)
        if len(markers) != 1 or len(lines) < 3 or min(lines) > 180 or max(lines) < 420:
            return False
        direction = goal.get("cognition_choice", 1 if markers[0] <= 375 else -1)
    if confirm:
        # 选中后显示预览。若一步跨过整个推荐区间，不能根据预览把两个选项来回切换。
        selected = min(options, key=lambda sign: abs(confirm.point[1] - options[sign].point[1]))
        if direction in (0, selected) or goal.get("cognition_choice") == selected:
            goal.pop("cognition_choice", None)
            return click(*confirm.point)
    if click(*options[direction or 1].point):
        goal["cognition_choice"] = direction or 1
        return True
    return False


def _effect_target(frame, goal=None):
    """指定区域的骰面先选高亮格，再从独立的下一帧确认。这里不处理移动。"""
    effect = (400, 330, 895, 805)
    # 已没有生效对象时，唯一按钮把本次骰面换成碎片，仍然保留本局和移动机会。
    skip_effect = frame.find("放弃", area=(1530, 940, 1740, 1030))
    if (skip_effect and frame.has("选择生效目标", area=PHASE)
            and frame.has("生效中", area=effect)
            and frame.has("没有符合条件的目标", area=SELECTION)
            and frame.has("+10", area=(1750, 940, 1900, 1030))
            and not frame.has("结算", "退出", "是否", contains=True)):
        if click(*skip_effect.point):
            if goal is not None:
                goal["_skip_empty_effect"] = True
            return True
        return False
    if (not frame.has("选择1个", "选择一个", "选择1处", "选择一处", area=effect, contains=True)
            or frame.has("已结算", area=effect)):
        return False
    confirm = frame.find("确认效果", "确认目标", "确认选择", "确定选择", area=BUTTON)
    transfers = frame.has("移动至", "移动到", "前往", "进入", "传送", area=effect, contains=True)
    if (confirm and frame.has("当前选中", area=SELECTION)
            and not frame.has("当前所在区域", "未选择", area=SELECTION)
            and frame.has("战斗", "精英", "事件", "奖励", "空白", "冒险", "交易", "虫群",
                          area=SELECTION, contains=True)):
        if transfers and _destination(frame) in ("", "冒险"):
            raise Intervention("骰面会移动角色，无法排除冒险区，已停止确认。")
        return click(*confirm.point)
    current, targets = _cells(frame)
    if not current:
        return False
    # 对会移除或转换区域的骰面，先用远离下一步路线的格子，保留认知和首领。
    skip = ("首领", "自我认知", "冒险") if transfers else ("首领", "自我认知")
    candidates = [pt for pt in targets if _kind(frame, *pt) not in skip]
    if not candidates:
        return False
    return click(*max(candidates, key=lambda pt: abs(pt[1] - current[1])))


def _boss(frame):
    """首领区域上下两张卡，选择后右下角的「请选择首领」会变成确认按钮。"""
    cards = []
    for top in (195, 518):
        area = (1050, top, 1795, top+310)
        boss = next((label for label in frame.texts((1050, top, 1795, top+78))
                     if re.search(r"[(（](完整|错误)[)）]", label.text)), None)
        if not boss or not frame.has("等级", area=(810, top+245, 1110, top+320), contains=True):
            return False
        fresh = frame.has("未收录", "未击败", "未挑战", area=area)
        cards.append((fresh, boss))
    if frame.has("请选择首领", area=BUTTON):
        _, choice = max(cards, key=lambda row: row[0])
        return click(*choice.point)
    button = frame.find("确认选择", area=BUTTON)
    return bool(button and click(*button.point))


def step(frame, mode, goal):
    moving = frame.has("选择移动目标", area=PHASE)
    if not moving:
        goal.pop("_alternatives", None)
        goal.pop("_blocked_moves", None)
    if mode not in (GOLD, SWARM):
        return False
    if frame.has("取消", "放弃并结算", "开拓力", "沉浸器", "星琼", "古老梦华", "是否覆盖",
                 area=(280, 210, 1650, 870), contains=True):
        return False
    if frame.has("首领区域", area=PHASE):
        return _boss(frame)
    enter = frame.find("进入位面", "进入下一位面", area=(740, 810, 1180, 980))
    if enter:
        goal.pop("_last_trotter", None)
        return click(*enter.point)
    # 骰面结算页和棋盘是两个画面。先用本次投出的效果，保留有限的重投和作弊次数。
    effect = frame.find("确认效果", area=(1300, 870, 1900, 1040))
    if effect and frame.has("快速投掷", "重投次数", "作弊次数", contains=True, area=(950, 35, 1900, 820)):
        description = "".join(row.text for row in frame.texts((1020, 455, 1900, 680)))
        if re.search(r"(?:移动至|移动到|传送到|传送至|前往|进入)[^，。；]{0,16}冒险", description):
            raise Intervention("本次骰面可能直接进入冒险区，已保留骰面，请手动更换效果。")
        return click(*effect.point)
    if mode == GOLD and frame.has("自我认知", "认知值", area=(1210, 115, 1910, 1000), contains=True):
        if _cognition(frame, goal):
            return True
    else:
        goal.pop("cognition_choice", None)
    if not frame.has("倒计时", "扰动等级", area=(200, 40, 850, 250)):
        return False
    if frame.has("选择效果目标", "选择目标区域", "选择作用目标", "选择生效目标", "选择区域", "选择目标",
                 area=PHASE):
        return _effect_target(frame, goal)
    if moving:
        return _movement(frame, mode, goal)
    return False
