"""两种模拟宇宙扩展共用的区域操作。由调用方核实模式、控制超时和复查进度。"""

from __future__ import annotations

import re
from functools import lru_cache

import cv2
import numpy as np

from module.logger import log
from tasks.weekly import divergent_cards as cards
from tasks.weekly import unknowable_ui as ui

from . import audience, revival, shop, turn_mode
from .actions import Intervention, TurnUnavailable, attack, click, hold, key, observe, sleep, turn, turn_left
from .goals import GOLD_PATHS, SWARM


_TITLE = (20, 15, 510, 175)
_CENTER_TITLE = (550, 40, 1370, 210)
_CHOICE_CONFIRM = (1430, 860, 1900, 1050)
_EVENT_BOX = (1040, 175, 1900, 1010)
_PROMPT = (1130, 540, 1650, 720)
_KEYCAP = (1030, 540, 1140, 690)
_FIELD = re.compile(
    r"(?:第[一二三123—]位面[-·—:：]?(?:区域)?|区域)[-·—:：]?"
    r"(战斗|精英|首领|自我认知|事件|遭遇|奖励|休整|交易|空白|冒险|虫群)"
)
_CHOICES = {
    "选择祝福": "blessing",
    "选择奇物": "relic",
    "选择回响构音": "blessing",
    "选择命途回响": "blessing",
    "选择回响交错": "blessing",
}
_INTERACTIONS = ("事件", "觐见装置", "自我认知", "勤见装置", "认知装置", "位面传送装置", "前往下一位面", "离开模拟宇宙")
_PROTECTED = ("开拓力", "沉浸器", "星琼", "古老梦华", "燃料", "购买", "复活装置", "下载装置")


def _hotkey(name, default):
    from module.config import cfg

    return cfg.get_game_hotkey(name, default)


def room_label(frame, *names):
    """小地图上方的圆点有时与区域名合并，优先使用未被合并的标题。"""
    area = (0, 0, 460, 70)
    return frame.find(*names, area=area) or next(
        (label for label in frame.texts(area) if label.text.strip("·。，,") in names), None)


def _blocked(frame):
    # 弹框背后仍可能看得见选卡按钮和区域名称。
    protected = _PROTECTED
    if (frame.has("状态效果", area=(1610, 150, 1910, 315), contains=True)
            and room_label(frame, "休整", "交易", "冒险")):
        # 远处的装置名称不影响移动。复活有独立的队伍和交互检查。
        protected = tuple(p for p in _PROTECTED if p not in ("复活装置", "下载装置"))
    return (frame.has("取消", "暂离", "继续进度", "放弃并结算", "结束并结算")
            or frame.has(*protected, area=(400, 330, 1340, 850), contains=True))


def _choice_title(frame):
    for area in (_TITLE, _CENTER_TITLE):
        title = frame.find(*_CHOICES, area=area)
        if title:
            return title.text
    return None


def _opening(frame, goal):
    """开拓初始奖励的三张牌间距小于战后选卡，直接以牌面文字为准。"""
    if not frame.has("开拓", area=(200, 720, 1720, 870)):
        return False
    preferred = "奇物" if "奇物" in (goal.get("target") or "") else "祝福"
    options = [label for label in frame.texts((250, 500, 1700, 715))
               if label.text.startswith("获得") and any(s in label.text for s in ("奇物", "祝福", "宇宙碎片"))]
    if not options:
        return False
    choice = max(options, key=lambda label: (preferred in label.text, "奇物" in label.text))
    if click(*choice.point) is False:
        return False
    sleep(.35)
    current = observe()
    confirm = current.find("确认", "确定", area=(750, 875, 1190, 1050))
    if (confirm and not _blocked(current) and current.has("开拓", area=(200, 720, 1720, 870))
            and current.has(choice.text, area=(250, 500, 1700, 715))):
        click(*confirm.point)
    return True


def _columns(frame, kind):
    """旧扩展的祝福间距是 408，奇物没有差分宇宙底部色带。用牌名核对列数。"""
    if kind == "blessing":
        titles = frame.texts((285, 440, 1635, 510))
        layouts = ((552, 960, 1368), (756, 1164))
        # 「甘露」等短标题可能漏识别。仅在整排命途和可见的牌名位置吻合时补足列数。
        paths = [row for row in frame.texts((285, 722, 1635, 765))
                 if row.text.strip("「」【】[]") in GOLD_PATHS]
        for centers in layouts:
            if (len(paths) == len(centers) and titles
                    and all(any(abs(label.point[0] - x) < 70 for label in paths) for x in centers)
                    and all(any(abs(label.point[0] - x) < 70 for x in centers) for label in titles)):
                return centers
    else:
        titles = frame.texts((285, 250, 1635, 355))
        layouts = ((490, 960, 1430), (725, 1195))
    for centers in layouts:
        if all(any(abs(label.point[0] - x) < 70 for label in titles) for x in centers):
            return centers
    if titles and all(abs(label.point[0] - 960) < 125 for label in titles):
        return (960,)
    return ()


def _discard_options(frame, mode):
    if (_blocked(frame) or not frame.has(mode, area=_TITLE) or not frame.has("丢弃祝福", area=_TITLE)
            or not frame.has("请选择要丢弃的祝福", area=_CENTER_TITLE)
            or not frame.has("确认", area=_CHOICE_CONFIRM)):
        return ()
    hsv = cv2.cvtColor(frame.pixels, cv2.COLOR_RGB2HSV)
    options = []
    for x in _columns(frame, "blessing"):
        title = frame.texts((x-90, 440, x+90, 510))
        path = frame.texts((x-90, 710, x+90, 775))
        quality = cards._quality(hsv, x, 535, "blessing")
        if len(title) != 1 or len(path) != 1 or not quality:
            return ()
        options.append((x, title[0].text, path[0].text.strip("「」【】[]"), cards.QUALITY[quality]))
    return tuple(options)


def discard_prompt(frame):
    body = frame.texts((300, 220, 1640, 865))
    if (len(body) == 4 and frame.has("提示", area=(850, 380, 1060, 450))
            and frame.has("取消", area=(600, 620, 910, 725))
            and frame.has("确认", area=(1020, 620, 1350, 725))):
        for row in frame.texts((680, 470, 1250, 580)):
            if match := re.fullmatch(r"确认丢弃祝福「([^「」]{1,30})」[？?]", row.text):
                return match[1]
    return None


def _discard(frame, mode, goal):
    """事件强制丢弃一张局内祝福。优先保留高星和当前命途，牌面变化时不确认。"""
    options = _discard_options(frame, mode)
    if not options or options != _discard_options(observe(), mode):
        return False
    x, title, _, _ = min(options, key=lambda opt: (opt[3], goal.get("path", "") in opt[2]))
    if not click(x, 458):
        return False
    sleep(.5)
    current = observe()
    if options != _discard_options(current, mode):
        return False
    if not click(*current.find("确认", area=_CHOICE_CONFIRM).point):
        return False
    for _ in range(3):
        sleep(.6)
        current = observe()
        if discard_prompt(current) == title:
            return click(*current.find("确认", area=(1020, 620, 1350, 725)).point)
        if current.has("取消", "是否", "确认", area=(300, 220, 1640, 865)):
            raise Intervention("丢弃祝福的提示与刚才选中的祝福不符，已停止确认。")
    return True


def _card(frame, title, goal):
    """复用差分宇宙的布局和图鉴图标，依次优先未收录、目标、命途和品质。"""
    kind = _CHOICES[title]
    rgb = cards.game_frame(frame.image)
    options = cards.detect_cards(rgb, kind)
    columns = _columns(frame, kind)
    if columns:
        aligned = []
        for x in columns:
            old = next((c for c in options if abs(c.x - x) < 80), None)
            new = (old and old.new) or frame.match(f"./assets/images/screen/divergent_universe/new_{kind}.png",
                                                  (x-195, 220, x+195, 880), .9)
            aligned.append(cards.Card(x, quality=old.quality if old else "", new=bool(new)))
        options = aligned
    if not options:
        return False

    def rank(card):
        labels = frame.texts((card.x - 212, 210, card.x + 212, 865))
        new = card.new or any(row.text in ("未收录", "未获得", "未收集", "图鉴未收集") for row in labels)
        target = goal.get("target") or ""
        match = any(len(name := row.text.strip("·「」")) >= 3 and name in target for row in labels)
        path = goal.get("path") or ""
        aligned = kind == "blessing" and path and any(path in row.text for row in labels)
        # 补回响构音时，先凑齐所选命途的祝福，再考虑图鉴收集。
        return bool(aligned and "回响构音" in target), new, match, bool(aligned)

    # 暗场转入中，布局检测默认返回中央单卡。没有任何卡面证据时不点。
    if not any(c.new or c.quality or c.recommendation for c in options) and not frame.texts((250, 250, 1670, 850)):
        return False
    highest = max(map(rank, options))
    chosen, _ = cards.choose_card([c for c in options if rank(c) == highest])
    current = observe()
    if _blocked(current) or _choice_title(current) != title:
        return False
    if columns:
        if columns != _columns(current, kind):
            return False
    elif not cards.selection_matches(rgb, cards.game_frame(current.image), kind, options):
        return False
    if click(chosen.x, 458) is False:
        return False
    sleep(.4)
    current = observe()
    if not _blocked(current) and _choice_title(current) == title:
        confirm = current.find("确认选择", "确认", "确定", "选择", area=_CHOICE_CONFIRM)
        if confirm:
            click(*confirm.point)
    return True


def _event(frame, goal):
    """右侧选项按命途、任务目标、收益排序，不处理涉及账号资源的选项。"""
    if any(re.search(r"(认知值|自我认知).{0,5}(提升|提高|增加|上升|降低|减少|下降)\d", row.text)
           for row in frame.texts(_EVENT_BOX)):
        # 认知变化仅由 board 根据推荐区间选择，读不到色条时绝不回退到默认第一项。
        return False
    costs = [l for l in frame.texts(_EVENT_BOX) if re.match(r"消耗\d+宇宙碎片[，,]", l.text)]
    if (costs and frame.has("查看已有祝福", area=(1300, 10, 1900, 140))
            and not frame.has(*(w for w in _PROTECTED if w != "购买"), area=_EVENT_BOX, contains=True)):
        # 银河好人等事件仅消耗本局碎片。标题和效果分行，选中后仍需复核确认按钮。
        confirm = frame.find("确认", "确定", area=_EVENT_BOX)
        if confirm:
            return click(*confirm.point)
        gain = [l for l in costs if "获得" in l.text]
        if gain:
            return click(*min(gain, key=lambda l: int(re.search(r"\d+", l.text)[0])).point)
    if frame.has(*_PROTECTED, area=_EVENT_BOX, contains=True):
        return False
    # 首领后的秘闻有时在正文里提到「获得」，优先点右栏的独立选择按钮。
    if frame.has("寰宇蝗灾", area=_TITLE) and frame.has("秘闻", area=(105, 750, 485, 980), contains=True):
        choice = frame.find("选择", area=(1350, 385, 1540, 990))
        if choice:
            return click(*choice.point)
    # 剧情对白也可能以「开头或提到命途和奖励。出现下箭头时还没到选项页。
    advance = frame.match("./assets/images/screen/divergent_universe/event_next.png", _EVENT_BOX, .92)
    if advance:
        return click(*advance) is not False
    button = frame.find("确定", "确认", "继续", "下一步", area=_EVENT_BOX)
    if button:
        click(*button.point)
        return True
    if (frame.has("寰宇蝗灾", area=_TITLE) and frame.has("秘闻", area=(105, 750, 485, 980), contains=True)
            and frame.has("查看已有祝福", area=(1370, 15, 1880, 140))):
        # 蝗灾首领后的命途抉择只有图标和叙述。标题与说明成对出现。
        # 四选时中间两张与二选的位置重叠。先核对首尾，漏读说明时保留原页复查。
        lines = frame.texts((1340, 197, 1850, 857))
        # 只有一条可选命途时卡片居中，核实标题和说明的相对位置，防止漏读多选卡。
        if len(lines) == 2:
            title, detail = sorted(lines, key=lambda row: row.point[1])
            if (abs(title.point[1] - 494) < 14 and abs(detail.point[1] - 536) < 14
                    and detail.point[1] - title.point[1] >= 30):
                return click(*title.point)
        for layout in ((222, 392, 575, 767), (304, 496, 676), (388, 599)):
            if any(not layout[0]-25 <= row.point[1] <= layout[-1]+90 for row in lines):
                continue
            choices = []
            for y in layout:
                rows = frame.texts((1340, y-25, 1850, y+90))
                if len(rows) < 2 or not any(abs(l.point[1]-y) < 25 for l in rows):
                    break
                choices.append(min(rows, key=lambda row: row.point[1]))
            else:
                return click(*next((l for l in choices if goal.get("path", "") and goal["path"] in l.text),
                                   choices[0]).point)
        return False
    path = goal.get("path") or ""
    target = goal.get("target") or ""

    def score(label):
        text = label.text
        return (bool(path and path in text), len(text) >= 3 and text in target,
                any(word in text for word in ("获得", "恢复", "强化", "祝福", "奇物")))

    narration = frame.has("模拟宇宙", area=_EVENT_BOX)
    options = [label for label in frame.texts(_EVENT_BOX)
               if (label.text.startswith(("【", "[")) or
                   (not narration and not label.text.startswith(("「", "“")) and any(score(label))))
               and not any(word in label.text for word in ("失去", "扣除", "消耗", "丢弃", "放弃"))]
    if options:
        click(*max(options, key=score).point)
        return True
    # 只有事件页面才使用星标/推进箭头模板。离开按钮留到无选项时处理。
    for icon in ("event_choose", "event_option", "event_leave"):
        p = frame.match(f"./assets/images/screen/divergent_universe/{icon}.png", _EVENT_BOX, .92)
        if p:
            click(*p)
            return True
    leave = frame.find("离开", "结束事件", area=_EVENT_BOX)
    if leave:
        click(*leave.point)
        return True
    return False


def _event_x(frame):
    """复用差分宇宙模型，在本次观察图上定位事件画框，不改全局截图。"""
    from module.automation import auto

    model = auto._get_yolo_session("./assets/model/divergent.onnx")
    size = auto._resolve_yolo_input_size(model)
    tensor, scale = auto._yolo_preprocess(frame.pixels[:, :, ::-1], size)
    predictions = model.run(None, {model.get_inputs()[0].name: tensor})[0][0]
    events = auto._yolo_postprocess(predictions, scale, ("door", "event"), ("event",), .25)
    centers = []
    for _, score, x1, y1, x2, y2 in events:
        if not (0 <= x1 < x2 <= 1920 and 90 < (y1+y2)/2 < 880):
            continue
        if score < .5 and room_label(frame, "奖励"):
            # 贝洛伯格的铁栅栏会被误判为画框，打断出口扫描。真实画框中央有发光图案。
            dx, dy = (x2-x1)/4, (y2-y1)/4
            core = frame.crop((round(x1+dx), max(0, round(y1+dy)), round(x2-dx), round(y2-dy)))
            if not core.size or np.mean(core.max(axis=2) > 100) < .05:
                continue
        centers.append(round((x1+x2)/2))
    return min(centers, key=lambda x: abs(x - 960), default=None)


def _approach(x):
    offset = x - 960
    if abs(offset) > 155:
        return hold("a" if offset < 0 else "d", .2 if abs(offset) < 250 else .4)
    return hold("w", .5)


def _sidestep(before, after):
    """前进后两侧场景都没移动，且小地图上有一处远敌时，向敌人所在侧绕开障碍。"""
    for area in ((345, 240, 600, 740), (1250, 240, 1520, 740)):
        prev, current = before.crop(area), after.crop(area)
        if current.std() < 10 or cv2.absdiff(prev, current).mean() > 5:
            return None

    direction = _enemy_direction(after)
    if direction:
        forward, offset = direction
        if forward > 0 and abs(offset) >= 6:
            return "a" if offset < 0 else "d"
    return None


def _enemy_direction(frame, *, ignore_trail=False):
    """以小地图的蓝色视锥为前方，返回单个远敌的前向和右向距离。"""
    r, g, b = frame.crop((60, 71, 220, 231)).astype(np.int16).transpose(2, 0, 1)
    y, x = np.mgrid[-80:80, -80:80]
    radius2 = x*x + y*y
    cone = (radius2 > 17**2) & (radius2 < 54**2) & (g-r > 15) & (b-r > 20)
    enemy = (radius2 > 40**2) & (radius2 < 78**2) & (r > 160) & (r-b > 70) & (r-g > 70)
    if ignore_trail and enemy.any():
        # 仙舟街道的小地图上，红色脚印的碎点偶尔与远敌同时出现。只用单个清晰红点转向。
        _, labels, stats, _ = cv2.connectedComponentsWithStats(enemy.astype(np.uint8))
        dots = [i for i, (_, _, w, h, area) in enumerate(stats[1:], 1)
                if 3 <= w <= 11 and 3 <= h <= 11 and 10 <= area <= 60]
        if len(dots) != 1:
            return None
        enemy = labels == dots[0]
    if not (500 <= cone.sum() <= 2500 and 10 <= enemy.sum() <= 60):
        return None
    if np.ptp(x[enemy]) > 10 or np.ptp(y[enemy]) > 10:
        return None
    dx, dy = x[cone].mean(), y[cone].mean()
    ex, ey = x[enemy].mean(), y[enemy].mean()
    length = np.hypot(dx, dy)
    if length < 15:
        return None
    return (dx*ex + dy*ey) / length, (dx*ey - dy*ex) / length


class ExitBlocked(Intervention):
    """找不到出口且已尝试过局部绕行。"""


def _mine_barrier(frame):
    """矿区坡顶的金色屏障有多条高亮竖线，左右两侧都能看见。"""
    r, g, b = cv2.split(frame.crop((300, 135, 1610, 625)).astype(np.int16))
    stripes = ((r > 140) & (g > 88) & (r-b > 38)).sum(axis=0) > 295
    # 避开角色特效、矿石和小块金色物件。屏障的闪烁也会使普通背景差分失效。
    return (stripes[:430].sum() >= 30 and stripes[-430:].sum() >= 30
            and np.count_nonzero(stripes[1:] & ~stripes[:-1]) >= 8)


def _walk_search(goal, *, advance=False):
    """没有转向条件时逐帧探路。入口允许先直走，已走到墙边则直接后退、横移。"""
    route = (("w", .65),) * 4 + (("s", 1.15), ("a", .85), ("s", 1.15), ("d", 1.4),
                               ("s", 1.15), ("a", 1.4), ("s", 1.15), ("d", 1.4))
    step = goal.get("exit_walk", 0 if advance else 4)
    if step >= len(route):
        raise ExitBlocked("无法转动视角，逐步移动后仍未找到目标，请解锁后继续。")
    goal["exit_walk"] = step + 1
    return hold(*route[step])


def _search_exit(frame, goal, marker=None, nav=None, previous_turn=None, *, keyboard=False):
    """可能已走过装置或被坡道边缘挡住。两侧背景都静止时才退回一步，下一帧重新找目标。"""
    swarm_room = room_label(frame, "事件·虫群", "战斗·虫群")
    if keyboard:
        nav = None
    if marker is not None:
        goal.pop("exit_walk", None)
    if nav and marker is None and "exit_sweep" in goal:
        # 战斗或事件结束后先扫一圈。每四次转向重新读文字，整圈没命中再恢复普通的分段探路。
        step = goal["exit_sweep"]
        if step < 14:
            goal["exit_sweep"] += nav.scan(min(4, 14 - step))
            goal["exit_refresh"] = True
            return True
    goal.pop("exit_sweep", None)
    if ((nav or keyboard) and marker is None and goal.get("exit_after_battle") and not goal.get("exit_left_slope")
            and "exit_scan" not in goal and room_label(frame, "首领") and _mine_barrier(frame)):
        # 退到坡下再找身后的装置。只退一次，下一帧重新检查敌人、交互和装置名。
        if not hold("s", 4.1):
            raise Intervention("未能从矿区屏障退回，已停止寻路。")
        goal["exit_left_slope"] = True
        goal["exit_scan"] = 0
        goal.pop("exit_view", None)
        goal.pop("exit_side", None)
        return True
    if (marker is None and goal.get("exit_samples") and not goal.get("exit_retraced")
            and room_label(frame, "事件", "战斗")
            and not frame.interaction_ready and not _locked(frame)):
        # 装置刚从正前方消失时可能已经走过头。先退回一步复核，避免直接跑到房间尽头。
        last = goal["exit_samples"][-1]
        if abs(last - 960) <= 250:
            goal["exit_retraced"] = True
            goal.pop("exit_samples")
            goal.pop("exit_view", None)
            return hold("s", .55)
    if marker is None and room_label(frame, "事件", "奖励") and not goal.get("wall_returned"):
        # 空间站弯道：经过装置后右手边是橙色屏障，正前方是灰墙。先退回通道再向左靠近。
        route = goal.get("wall_return")
        if route is None:
            r, g, b = cv2.split(frame.crop((1400, 170, 1750, 860)).astype(np.int16))
            wall = frame.crop((480, 180, 830, 465))
            if (np.mean((r > 160) & (r-g > 40) & (g-b > 10)) > .085
                    and wall.std() < 18 and 35 < wall.mean() < 105):
                route = [("s", 1.66), ("a", .67), ("s", .72), ("s", .65)]
                goal["wall_return"] = route
        if route:
            key_name, seconds = route.pop(0)
            if not route:
                goal["wall_returned"] = True
            return hold(key_name, seconds)
    if keyboard and marker is None:
        side = goal.pop("exit_side", None)
        if side:
            return hold(side, .85)
        return _walk_search(goal, advance="exit_scan" not in goal)
    # 事件结束后可能正对橙金色屏障，沿屏障横移找不到身后的出口。
    if marker is None and "exit_scan" not in goal and room_label(frame, "事件"):
        r, g, b = cv2.split(frame.crop((300, 135, 1610, 625)).astype(np.int16))
        gold = (r > 212) & (g > 126) & (r - b > 82) & (g - b > 28)
        if gold.sum() > 25000 and gold.sum(axis=1).max() > 680:
            goal["exit_scan"] = 1
            goal.pop("exit_side", None)
            goal.pop("exit_view", None)
            return turn_left()
    # 战斗区或虫群事件的弯道尽头，装置可能完全在侧面。分段转向，每次都先复查画面。
    if "exit_scan" in goal and marker is None:
        step = goal["exit_scan"]
        if step >= (22 if swarm_room else 14):
            raise ExitBlocked("转向后仍未找到出口，请走到觐见装置旁再继续。")
        # 虫群房间的楼梯旁有盲角。回到路口后再向左找装置，每一小步都复查交互提示。
        if 14 <= step < 17:
            if not hold("w", (.65, .65, .55)[step-14]):
                raise Intervention("未能返回虫群区域的路口，已停止寻找出口。")
            goal["exit_scan"] += 1
            return True
        if nav:
            limit = 14 if step < 14 else 22
            goal["exit_scan"] += nav.scan(min(4, limit - step))
            goal["exit_refresh"] = True
            return True
        if not turn_left():
            raise Intervention("转向未执行，已停止寻找出口。")
        goal["exit_scan"] += 1
        return True
    goal.pop("exit_scan", None)
    side = goal.pop("exit_side", None)
    if side and marker is None:
        return hold(side, .85)
    detour = goal.pop("exit_detour", None)
    if detour and marker is not None:
        goal["exit_bypass"] = True
        return hold(detour, 1.05)
    if goal.pop("exit_bypass", False):
        return hold("w", .9)
    close_to_center = 250 if not keyboard and room_label(frame, "事件", "休整", "首领·虫群", "虫群·首领") else 155
    if marker is not None:
        # 桌椅前的微小左右移动会改变背景，但装置仍在同一位置。
        samples = goal.setdefault("exit_samples", [])
        if nav and abs(marker - audience.CENTER) <= audience.TOLERANCE:
            # 镜头已经对准，转向前的偏移不能再作为横移受阻的证据。
            # 前进是否受阻仍由下方两侧背景的变化判断。
            samples.clear()
        samples.append(marker)
        del samples[:-5]
        # 锁屏时短按横移，每步可能只靠近中心二十多像素。连续靠近不计作被桌椅挡住。
        if keyboard and len(samples) == 5 and all(
                abs(a - 960) - abs(b - 960) > 22 for a, b in zip(samples, samples[1:])):
            samples[:] = [marker]
        if (len(samples) == 5 and max(samples) - min(samples) < 145
                and not all(abs(pos - 960) <= close_to_center for pos in samples)):
            attempts = goal.get("exit_retries", 0)
            if attempts >= 2:
                raise ExitBlocked("多次绕行后仍未接近觐见装置，请手动走到装置旁。")
            goal.pop("exit_samples")
            goal.pop("exit_view", None)
            goal["exit_retries"] = attempts + 1
            goal["exit_detour"] = "a" if (marker < 960) != bool(attempts) else "d"
            return hold("s", .45)
    else:
        goal.pop("exit_samples", None)
    if nav and marker is not None and abs(marker - 960) > audience.TOLERANCE:
        # 转向后画面必然变化。只有前进后才使用两侧背景判断是否被桌椅挡住。
        goal.pop("exit_view", None)
        last_turn = nav.approach(marker, previous_turn)
        if last_turn:
            goal["exit_turn"] = last_turn
        goal["exit_refresh"] = True
        return True
    if marker is not None and abs(marker - 960) > close_to_center:
        # 靠柜台一侧横移会被挡住。目标没有靠近中心时，先向前走出柜台的范围。
        previous = goal.get("exit_offset")
        goal["exit_offset"] = marker
        if previous is None or abs(marker - previous) > 22:
            goal.pop("exit_view", None)
            return _approach(marker)
    goal.pop("exit_offset", None)
    sides = tuple(cv2.resize(frame.crop((x, 345, x+250, 710)), (48, 48)) for x in (335, 1240))
    prev = goal.get("exit_view")
    goal["exit_view"] = sides
    if prev and all(b.std() > 8 and cv2.absdiff(a, b).mean() < 6 for a, b in zip(prev, sides)):
        attempts = goal.get("exit_retries", 0)
        backstep = swarm_room or room_label(frame, "首领", "首领·虫群", "虫群·首领", "休整")
        # 尼尔迪斯牌等事件会触发战斗。战后走到路障时，横移仍沿着围栏，需要退回空地再转向。
        event_wall = nav and goal.get("exit_after_battle") and room_label(frame, "事件")
        if marker is None and (event_wall or backstep or room_label(frame, "战斗")
                               or (nav and room_label(frame, "空白", "奖励", "精英"))):
            goal.pop("exit_view")
            if backstep or nav:
                # 贴墙转向时镜头会被角色遮住。先退回房间，下一帧优先核对交互和装置。
                if not hold("s", 1.85 if event_wall else .85):
                    raise Intervention("未能从墙边退回，请手动走到区域出口旁。")
                goal["exit_scan"] = 0
                return True
            goal["exit_scan"] = 1
            return turn_left()
        if attempts >= 2:
            raise ExitBlocked("区域出口受阻，请走到觐见装置旁再继续。")
        goal.pop("exit_view")
        goal["exit_retries"] = attempts + 1
        if marker is not None:
            # 装置在视野中央但前进受阻，先横向绕开桌椅，再向前走出障碍范围。
            goal["exit_bypass"] = True
            return hold("a" if (marker < 960) != bool(attempts) else "d", .85)
        goal["exit_side"] = "d" if attempts == 0 else "a"
        return hold("s", .85)
    if nav and marker is not None:
        # 靠近后角色会遮住光带，短按后常常只剩名称。已对准且读到装置名时，
        # 沿用普通寻路的一步，随后完整复查交互、敌人和方向。
        if any(s.point[0] == marker and s.text in ("觐见装置", "勤见装置")
               for s in frame.texts((0, 115, 1660, 525))):
            if not hold("w", .5):
                raise Intervention("未能向觐见装置前进，已停止寻路。")
        else:
            nav.approach(marker)
        goal["exit_refresh"] = True
        return True
    return hold("w", .5 if marker is not None else .65)


def _crate_corner(frame):
    """仙舟战斗区重进后直路尽头，左侧木箱、右侧绿色恢复罐，背后是蓝色窗框。"""
    if not frame.has("战斗", area=(0, 0, 460, 70)):
        return False
    def pixels(area, low, high):
        hsv = cv2.cvtColor(frame.crop(area), cv2.COLOR_RGB2HSV)
        return cv2.countNonZero(cv2.inRange(hsv, low, high))

    return (pixels((1040, 110, 1480, 615), (42, 110, 178), (88, 255, 255)) > 850
            and pixels((95, 420, 600, 735), (7, 35, 75), (28, 200, 220)) > 22000
            and pixels((730, 132, 1080, 352), (95, 60, 52), (131, 255, 210)) > 17000)


def _merchant_x(frame):
    """商人头顶的金色标志只用于靠近，交互时另行核对名字。"""
    hsv = cv2.cvtColor(frame.crop((260, 85, 1725, 500)), cv2.COLOR_RGB2HSV)
    rest = room_label(frame, "休整")
    mask = cv2.inRange(hsv, (13, 45, 150), (28, 195, 255)) if rest else cv2.inRange(hsv, (15, 55, 174), (26, 165, 255))
    if rest:
        mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((4, 4), np.uint8))
    shops = [260 + x + w // 2 for x, y, w, h, size in cv2.connectedComponentsWithStats(mask)[2][1:]
             if 24 <= w <= 46 and 27 <= h <= 55 and 510 <= size <= 1750]
    return min(shops, default=None)


def _approach_revival(frame, goal, prompt, interact):
    """只顺路靠近名称唯一的复活装置，交互前逐帧核实阵亡槽位。"""
    previous = goal.pop("revive_slots", None)
    if (goal.get("revive_visited") or not shop.can_spend(goal.get("target", ""))
            or not room_label(frame, "休整", "交易") or _locked(frame)
            or frame.has("紧锁", "沉浸奖励", "星琼", "开拓力", "燃料", "古老梦华", "购买", contains=True)):
        return False
    markers = [row.point[0] for row in frame.texts((0, 115, 1660, 525)) if row.text == "复活装置"]
    if prompt:
        if [row.text for row in frame.texts(_PROMPT)] != ["复活装置"]:
            return False
    elif len(markers) != 1:
        return False
    slots = revival.fallen_slots(frame)
    if not slots:
        return False
    steps = goal.get("revive_steps", 0)
    if steps >= 10:
        goal["revive_visited"] = True
        return False
    goal["revive_steps"] = steps + 1
    goal["revive_slots"] = slots
    if slots != previous:
        return True
    if prompt:
        goal["revive_visited"] = True
        if key(interact):
            goal["revive_requested"] = slots
    else:
        _approach(markers[0])
    return True


def _approach_merchant(frame, goal, prompt, interact):
    """顺路经过交易或休整区时尝试购物，找不到商人就继续走向出口。"""
    previous_side = goal.pop("exit_merchant_side", None)
    if prompt:
        choices = [row.text for row in frame.texts(_PROMPT) if re.search(r"[\u4e00-\u9fff]", row.text)]
        if (choices == ["下载装置"] and room_label(frame, "休整")
                and goal.get("shop_steps", 0) < 10 and goal.get("exit_download_steps", 0) < 4):
            # 走到下载装置之前的横移不能耗掉绕过它的机会。仍计入该房间找商人的总步数。
            goal["exit_download_steps"] = goal.get("exit_download_steps", 0) + 1
            goal["shop_steps"] = goal.get("shop_steps", 0) + 1
            return hold("w", .93)
        if choices == ["螺丝咕姆"] or (choices == ["黑塔"] and room_label(frame, "休整")):
            goal["shop_visited"] = True
            goal["merchant"] = choices[0]
            key(interact)
            return True
        return False
    attempts = goal.get("shop_steps", 0)
    x = _merchant_x(frame)
    if attempts >= 10:
        goal["shop_visited"] = True
        return False
    if x is None:
        # 入口处金色图标可能和背景招牌重叠。继续按原路线走，途中再复核几帧。
        misses = goal.get("shop_misses", 0) + 1
        goal["shop_misses"] = misses
        if misses >= (4 if room_label(frame, "休整") else 2):
            goal["shop_visited"] = True
        return False
    goal["shop_steps"] = attempts + 1
    if abs(x - 960) <= 185:
        return hold("w", .85)
    side = "a" if x < 960 else "d"
    if room_label(frame, "休整"):
        # 屏障的金色闪光和商人图标可能轮流被选中。方向突然反转时先前进一小步，
        # 下一帧照常核对交互提示，避免在入口来回横移耗完找商人的步数。
        if previous_side and side != previous_side:
            return hold("w", .5)
        goal["exit_merchant_side"] = side
    return hold(side, .36 if abs(x - 960) < 320 else .63)


@lru_cache(maxsize=1)
def _gap_templates():
    # 觐见标记有亮边、深色底和白色圆心，随光效略微缩放。
    icon = np.full((57, 57), 100, np.uint8)
    outline = np.int32([[28, 2], [38, 17], [54, 28], [38, 39],
                        [28, 54], [18, 39], [2, 28], [18, 17]])
    cv2.fillPoly(icon, [outline], 45)
    cv2.polylines(icon, [outline], True, 198, 3)
    cv2.circle(icon, (28, 28), 7, 231, -1)
    icon = cv2.GaussianBlur(icon, (7, 7), 2)
    return tuple(cv2.resize(icon, (size, size)) for size in (53, 57, 61))


def _gap_diamond(frame):
    """定位命途狭间的觐见标记。只引导走位，交互由文字和按键提示确认。"""
    band = frame.crop((40, 296, 1600, 396))
    gray = cv2.cvtColor(band, cv2.COLOR_RGB2GRAY)
    best, center = .36, None
    for template in _gap_templates():
        _, score, _, (x, y) = cv2.minMaxLoc(cv2.matchTemplate(gray, template, cv2.TM_CCOEFF_NORMED))
        half = template.shape[0] // 2
        x, y = x + half, y + half
        if score < best or not 338 <= 296 + y <= 356:
            continue
        core = band[y-5:y+6, x-5:x+6]
        if np.count_nonzero(core.min(axis=2) > 175) >= 55:
            best, center = score, 40 + x
    return center


def _gap_exit(frame, goal, *, keyboard=False):
    """觐见完毕后，传送门可能在视野外。只转向或靠近，交互仍要等「离开」。"""
    # 门边是很亮的细线，可能被角色分成两段。排除左上角小地图和角色白发。
    white = (frame.crop((30, 100, 1660, 610)).min(axis=2) > 206).astype(np.uint8)
    white[:240, :235] = 0
    white[265:, 800:1080] = 0
    shapes = cv2.connectedComponentsWithStats(cv2.dilate(white, np.ones((9, 9), np.uint8)))[2][1:]
    edges = [(x, x+w) for x, y, w, h, area in shapes
             if y < 242 and w >= 25 and h >= 90 and area >= 1400]
    if edges:
        left, right = min(x for x, _ in edges), max(x for _, x in edges)
        if right - left < 580:
            goal.pop("exit_gap_scan", None)
            goal.pop("exit_walk", None)
            offset = 30 + (left+right)//2 - 960
            if abs(offset) <= 110:
                return hold("w", .45)
            if keyboard:
                return hold("a" if offset < 0 else "d", min(.65, abs(offset)/510))
            return turn(round(max(-225, min(225, offset * .51))))
    if keyboard:
        return _walk_search(goal)
    steps = goal.get("exit_gap_scan", 0)
    if steps >= 22:
        raise Intervention("已在命途狭间转向查找一圈，仍未找到传送门。请走到「离开」提示旁再继续。")
    goal["exit_gap_scan"] = steps + 1
    return turn(-228)


def _field(frame, kind, goal, mode):
    keyboard = not turn_mode.can_turn()
    if keyboard != goal.get("keyboard_navigation", False):
        goal["keyboard_navigation"] = keyboard
        # 切换时不沿用视角估算。保留障碍物和已尝试的步数，避免反复锁屏使重试无上限。
        goal.pop("exit_turn", None)
        goal.pop("exit_sweep", None)
        if keyboard:
            log.info("前台转向暂不可用，后台模式将按画面分步移动。")
        else:
            log.info("前台已恢复可用，寻路时可以重新转动视角。")
    try:
        return _navigate(frame, kind, goal, mode, keyboard=keyboard)
    except TurnUnavailable:
        # 转向被取消，旧帧不能用来决定下一步按键。
        goal["exit_refresh"] = True
        return False


def _navigate(frame, kind, goal, mode, *, keyboard):
    if not keyboard:
        goal.pop("exit_walk", None)
    # 只在转向后的下一次区域观察中使用。遇到交互、战斗或绕行时不沿用旧方向。
    previous_turn = goal.pop("exit_turn", None)
    if kind != "冒险":
        goal.pop("approach_adventure", None)
    interact = _hotkey("hotkey_interact", "f")
    prompt = audience.prompt(frame, interact) if mode == SWARM else (
        frame.interaction_ready or frame.has(interact.upper(), area=_KEYCAP)
        or frame.match(f"./assets/images/share/base/key_prompts/{interact}.png", _KEYCAP, .88))
    if mode == SWARM and kind in ("交易", "休整") and _approach_revival(frame, goal, prompt, interact):
        return True
    if (kind in ("交易", "休整") and goal.get("shop_enabled") and not goal.get("shop_visited")
            and _approach_merchant(frame, goal, prompt, interact)):
        return True
    if prompt:
        goal.pop("enemy_scan", None)
        for name in ("exit_view", "exit_retries", "exit_side", "exit_bypass", "exit_scan", "exit_offset", "exit_sweep",
                     "exit_samples", "exit_detour", "exit_retraced", "edge_step", "scenery", "bypass",
                     "wall_return", "wall_returned", "exit_gap_x", "exit_gap_turns", "exit_walk"):
            goal.pop(name, None)
        if frame.has("冒险", area=_PROMPT, contains=True):
            raise Intervention("当前交互会通往冒险区，已停止交互，请选择其他出口。")
        if kind == "冒险" and frame.has("开始挑战", area=_PROMPT):
            if (goal.get("pot_challenge") and not goal.get("pot_started")
                    and [s.text for s in frame.texts(_PROMPT)] == ["开始挑战"]):
                goal["pot_started"] = True
                goal["approach_adventure"] = 0
                return key(interact)
            raise Intervention("冒险区需要手动完成限时挑战。请领取宝箱并走到觐见装置旁，再运行原任务。")
        if kind == "冒险" and frame.has("下载装置", area=_PROMPT):
            if goal.get("approach_adventure", 0) >= 5:
                return False
            goal["approach_adventure"] = goal.get("approach_adventure", 0) + 1
            return hold("w", 1.4)
        if kind == "冒险" and [s.text for s in frame.texts(_PROMPT)] == ["普通战利品"]:
            return key(interact)
        if kind in ("交易", "休整") and frame.has("螺丝咕姆", "黑塔", "斯蒂芬", "复活装置", "下载装置", area=_PROMPT):
            device = frame.find("觐见装置", "勤见装置", area=(30, 115, 1660, 495))
            if device:
                x = device.point[0]
                if not 580 <= x <= 1340:
                    return hold("a" if x < 580 else "d", .55)
                return hold("w", .55)
            if (mode == SWARM and kind == "交易" and goal.get("leaving_shop")
                    and goal.get("shop_exit_steps", 0) < 2
                    and [s.text for s in frame.texts(_PROMPT) if re.search(r"[一-龥]", s.text)] == ["螺丝咕姆"]):
                # 退出祝福商店后提示仍在商人身上，前方装置常只看得到光带。
                marker = audience.locate(frame)
                if marker is not None and abs(marker - audience.CENTER) <= 340:
                    goal["shop_exit_steps"] = goal.get("shop_exit_steps", 0) + 1
                    return hold("w", .85)
            if (kind == "休整" and goal.get("shop_visited") and frame.has("黑塔", area=_PROMPT)
                    and goal.get("shop_exit_steps", 0) < 2):
                goal["shop_exit_steps"] = goal.get("shop_exit_steps", 0) + 1
                return hold("a", 1.1)
            if ((kind == "休整" or goal.get("revive_visited")) and frame.has("复活装置", area=_PROMPT)
                    and goal.get("revive_detour", 0) < 2):
                # 复活装置紧挨入口左侧，会挡住远处的觐见装置。只移动，不交互。
                goal["revive_detour"] = goal.get("revive_detour", 0) + 1
                return hold("d", 1.05)
        # 按键只能触发当前高亮项。多个选项同时在场时不要对着沉浸奖励等装置按键。
        if frame.has(*_PROTECTED, "沉浸奖励", "紧锁", "黑塔", area=_PROMPT, contains=True):
            return False
        choices = [row for row in frame.texts(_PROMPT)
                   if row.text in _INTERACTIONS or _FIELD.fullmatch(row.text)
                   or (kind == "命途狭间" and row.text in ("觐见", "离开"))]
        if len(choices) != 1:
            return False
        if mode == SWARM and any("见装置" in item.text for item in choices):
            if not frame.ocr_read or len([s for s in frame.texts(_PROMPT) if re.search(r"[一-龥]", s.text)]) != 1:
                return False
        sent = key(interact)
        if sent and mode == SWARM and kind == "命途狭间":
            goal["exit_gap_leaving"] = choices[0].text == "觐见"
            goal.pop("exit_gap_scan", None)
            goal.pop("exit_gap_approach", None)
        if sent and mode == SWARM and choices[0].text == "事件":
            goal["exit_sweep"] = 0
        return sent
    if _locked(frame):
        goal.pop("exit_walk", None)
        goal.pop("enemy_scan", None)
        goal.pop("exit_scan", None)
        goal.pop("exit_sweep", None)
        # 锁定发生在普攻射程外。每次靠近一小段再复查，避免表演攻击动画却没有缩短距离。
        if hold("w", .65) is False:
            return False
        near = observe()
        if not _blocked(near) and not near.battle and _locked(near):
            direction = _sidestep(frame, near)
            if direction:
                return hold(direction, .65) is not False
            # 近敌在坡道侧后方时，前进和普攻都可能无法触发战斗。
            # 连续两次未移动才尝试侧移，下一帧必须重新识别锁定。
            sides = tuple(cv2.resize(near.crop((x, 380, x+245, 730)), (50, 38)) for x in (320, 1210))
            last = goal.get("enemy_view")
            goal["enemy_view"] = sides
            if last and all(b.std() > 8 and cv2.absdiff(a, b).mean() < 7 for a, b in zip(last, sides)):
                n = goal.get("enemy_retries", 0)
                if n >= 3:
                    raise Intervention("已锁定敌人，但多次调整站位仍未进入战斗。请手动接近敌人。")
                goal.pop("enemy_view")
                goal["enemy_retries"] = n + 1
                return hold(("d", "a", "s")[n], (.9, 1.4, .8)[n])
            attack()
        return True
    goal.pop("enemy_view", None)
    goal.pop("enemy_retries", None)
    # 虚无的空白区随机变成事件或战斗后，区域标题仍是“空白”。战后不再追逐
    # 被误认成画框的栅栏和装置。回到棋盘时与其他 exit_ 状态一起清除。
    check_blank = mode == SWARM and kind == "空白" and not goal.get("exit_after_battle")
    if kind in ("事件", "遭遇", "奖励", "自我认知") or check_blank:
        center = _event_x(frame)
        # 画框消失后模型有时会框住装置本身。名称与检测框重合时用装置导航。
        if (mode == SWARM and center is not None
                and any(re.fullmatch(r".见装置", s.text) for s in frame.texts((center-65, 115, center+66, 525)))):
            center = None
        if center is not None:
            goal.pop("exit_scan", None)
            goal.pop("exit_view", None)
            goal.pop("exit_side", None)
            # 前方有木箱或围栏时角色持续跑步，但画框的相对大小和位置不会变化。
            # 用两侧场景做差，横移绕开后先走过障碍，再重新对准事件。
            scenery = np.hstack([frame.crop((x, 335, x+245, 675)) for x in (412, 1195)])
            sample = cv2.resize(scenery, (52, 36))
            last = goal.get("scenery")
            goal["scenery"] = sample
            if goal.pop("bypass", False):
                return hold("w", .95)
            if last is not None and sample.std() > 12 and cv2.absdiff(last, sample).mean() < 4:
                goal.pop("scenery")
                goal["bypass"] = True
                return hold("d" if center < 960 else "a", .75)
            _approach(center)
            return True
    # 通关后区域标题仍然显示“战斗”。优先走向已出现的装置，避免继续普攻空场。
    markers = [label.point[0] for label in frame.texts((0, 115, 1660, 850))
               if (label.text in _INTERACTIONS[1:] or re.fullmatch(r".见装置", label.text))
               and not (1020 <= label.point[0] < 1660 and 525 <= label.point[1] < 750)]
    nav = None
    shopping = kind in ("交易", "休整") and goal.get("shop_enabled") and not goal.get("shop_visited")
    if (mode == SWARM or keyboard) and not shopping and kind not in ("冒险", "命途狭间"):
        nav = audience.navigator(frame, interact)
        # 角色栏可能盖住右侧装置。只扩展对装置名的搜索，不扩大交互提示的范围。
        markers.extend(s.point[0] for s in frame.texts((1660, 115, 1920, 525))
                       if re.fullmatch(r".见装置", s.text)
                       or (kind == "精英" and re.fullmatch(r"[觐勤]见装光", s.text)))
    if markers:
        marker = min(markers, key=lambda x: abs(x - 960))
        return _search_exit(frame, goal, marker, nav, previous_turn, keyboard=keyboard)
    if kind == "战斗" and room_label(frame, "战斗·虫群"):
        # 雪地小屋会遮住装置名称的前半部分。只用残缺标签绕行，不直接交互。
        partial = next((s for s in frame.texts((50, 145, 1640, 485))
                        if s.text.endswith("装置") and len(s.text) <= 3 and abs(s.point[0]-960) > 330), None)
        if partial and not goal.get("edge_step"):
            goal["edge_step"] = True
            goal["exit_side"] = "a" if partial.point[0] < 960 else "d"
            goal.pop("exit_scan", None)
            return hold("s", .95)
    direction = _enemy_direction(frame, ignore_trail=mode == SWARM) if kind in ("战斗", "精英", "虫群") else None
    if direction:
        nav = None
        goal.pop("exit_sweep", None)
        # 还没锁定的敌人可能在身后，此时找不到觐见装置。每转一次就复核小地图。
        forward, offset = direction
        if keyboard:
            if goal.get("enemy_scan", 0) >= 12:
                raise Intervention("多次按小地图移动仍未接近敌人，请解锁后继续。")
            goal["enemy_scan"] = goal.get("enemy_scan", 0) + 1
            goal.pop("exit_walk", None)
            goal.pop("exit_scan", None)
            if abs(offset) > abs(forward):
                return hold("a" if offset < 0 else "d", .65)
            return hold("s" if forward < 0 else "w", .65)
        if forward < abs(offset) * 1.2 and goal.get("enemy_scan", 0) < 12:
            goal["enemy_scan"] = goal.get("enemy_scan", 0) + 1
            goal.pop("exit_scan", None)
            goal.pop("exit_view", None)
            if mode == SWARM and abs(offset) > 12 and 2 <= goal["enemy_scan"] <= 4:
                # 若横移后敌人仍在侧面，转向路口，避免再次朝原来的墙面前进。
                return turn(240 if offset > 0 else -240)
            if abs(offset) > 36 and goal["enemy_scan"] <= 3:
                return hold("a" if offset < 0 else "d", .85)
            return turn_left()
    # 首领战后传送装置可能在画面最左侧，只能看到名称末尾。只横移找全名，不直接交互。
    if (kind == "首领" and frame.has("装置", area=(0, 145, 42, 475))
            and not goal.get("edge_step")):
        goal["edge_step"] = True
        return hold("a", .55)
    if nav and (marker := nav.target(frame)) is not None:
        return _search_exit(frame, goal, marker, nav, keyboard=keyboard)
    if (keyboard and not nav and not shopping and kind not in ("冒险", "命途狭间")
            and (marker := audience.locate(frame)) is not None):
        return _search_exit(frame, goal, marker, keyboard=True)
    portals = ui.portal_targets(frame, stop_on_match=True)
    if portals:
        _approach(portals[0].point[0])
        return True
    if kind == "命途狭间":
        if mode == SWARM and goal.get("exit_gap_leaving"):
            return _gap_exit(frame, goal, keyboard=keyboard)
        previous = goal.pop("exit_gap_x", None)
        # 觐见前，角色白发也可能被识别成亮门。先转向菱形，避免追着角色横移。
        if mode == SWARM and (center := _gap_diamond(frame)) is not None:
            steps = goal.get("exit_gap_approach", 0)
            if steps >= 14:
                raise Intervention("多次靠近命途狭间的菱形仍未出现「觐见」提示，已停止移动。")
            goal["exit_gap_approach"] = steps + 1
            offset = center - 960
            if abs(offset) <= 150:
                return hold("w", .83)
            if keyboard:
                return hold("a" if offset < 0 else "d", min(.65, abs(offset)/510))
            return turn(max(-262, min(262, round(offset * .5))))
        # 没有普通棋盘和路标，靠近前方黑金色菱形光点，接近后由交互提示接管。
        # 交互过的菱形会变成长约 200~400 像素的亮色传送门。
        glow = frame.crop((50, 105, 1570, 590))
        mask = cv2.dilate((glow.min(axis=2) > 160).astype(np.uint8), np.ones((11, 11), np.uint8))
        gates = [x+50+w//2 for x, y, w, h, area in cv2.connectedComponentsWithStats(mask)[2][1:]
                 if h > 165 and w > 55 and 1.35 < h/w < 3.6 and area > 3500]
        if len(gates) == 1:
            # 靠近大门时横移半秒就会跨过中心。随偏差缩步，居中后不再追逐背景星光。
            offset = gates[0] - 960
            if abs(offset) <= 100:
                return hold("w", .65)
            return hold("a" if offset < 0 else "d", min(.65, abs(offset)/510))
        band = frame.crop((65, 295, 1580, 395))
        bright = (band.min(axis=2) > 175).astype(np.uint8)
        shapes = cv2.connectedComponentsWithStats(cv2.dilate(bright, np.ones((3, 3), np.uint8)))[2][1:]
        xs = [65+x+w//2 for x, y, w, h, area in shapes
              if 11 <= w <= 65 and 5 <= h <= 35 and 80 <= area <= 1100 and 20 < y+h//2 < 80]
        if len(xs) == 1 and abs(xs[0]-960) > 150:
            if mode == SWARM and previous is not None and abs(xs[0] - previous) < 25:
                # 脚下有障碍时横移不会让光点靠近中心。改为转动镜头，下一帧重新找光点。
                attempts = goal.get("exit_gap_turns", 0)
                if attempts >= 2:
                    raise Intervention("命途狭间多次调整后仍未靠近光点，已停止移动。")
                moved = hold("s", .55) if keyboard else turn(round(max(-240, min(240, (xs[0] - 960) * .82))))
                if not moved:
                    raise Intervention("命途狭间转向未执行，已停止移动。")
                goal["exit_gap_turns"] = attempts + 1
                return True
            goal["exit_gap_x"] = xs[0]
            return hold("a" if xs[0] < 960 else "d", min(1.4, abs(xs[0]-960)/430))
        goal.pop("exit_gap_turns", None)
        if keyboard and not xs:
            return _walk_search(goal, advance=True)
        return hold("w", .65)
    if kind in ("战斗", "精英", "首领", "虫群", "自我认知", "事件", "奖励", "遭遇", "休整", "交易", "空白"):
        # 只迈一小步。下轮必须重新识别标题、敌人锁定和交互键。
        return _search_exit(frame, goal, nav=nav, keyboard=keyboard)
    if kind == "冒险" and goal.get("approach_adventure", 0) < 15:
        goal["approach_adventure"] = goal.get("approach_adventure", 0) + 1
        if goal.get("pot_started") and frame.has("剩余时间", area=(730, 0, 1190, 195)):
            direction = "w" if goal["approach_adventure"] < 4 else "a"
            hold(direction, 1.45 if direction == "w" else 1.1)
            attack()
            sleep(.7)
            return attack()
        return hold("w", .65)
    return False


def _locked(frame):
    return frame.target_locked or any(re.match(r"等级\d+", row.text) for row in frame.texts((620, 20, 1300, 105)))


def step(frame: ui.Frame, mode: str, goal: dict) -> bool:
    """每次只处理一个已确认页面。返回值表示已处理，胜负和领奖必须由外层复核。"""
    if mode not in ("黄金与机械", "寰宇蝗灾") or _blocked(frame):
        return False
    close = frame.find("点击空白处继续", area=(550, 730, 1370, 1080))
    if close:
        click(*close.point)
        return True
    result = frame.find("返回主界面", area=(450, 880, 1500, 1050))
    if result:
        click(*result.point)
        return True
    if frame.has("战斗失败", "挑战失败", "全队已倒下", "探索成功", "探索失败", area=(420, 40, 1500, 650)):
        leave = frame.find("退出关卡", "返回", "结束探索", "终止战斗并结算", area=(400, 820, 1900, 1060))
        if leave:
            click(*leave.point)
            return True
        return False
    if frame.has("开拓", area=_CENTER_TITLE, contains=True) and frame.has("模拟宇宙", mode, area=_TITLE):
        return _opening(frame, goal)
    if frame.has("丢弃祝福", area=_TITLE):
        return _discard(frame, mode, goal)
    title = _choice_title(frame)
    if title:
        return _card(frame, title, goal)
    if frame.battle:
        goal.pop("exit_walk", None)
        goal.pop("enemy_scan", None)
        goal["exit_after_battle"] = True
        if mode == SWARM:
            goal.pop("exit_turn", None)
            goal["exit_sweep"] = 0
        # 仅在两帧均确认自动战斗关闭时才切换，避免在加载和退场时误按。
        disabled = "./assets/images/share/base/not_auto.png"
        area = (0, 900, 160, 1040)
        if frame.match(disabled, area, .9):
            check = observe()
            if check.battle and not _blocked(check) and check.match(disabled, area, .9):
                key(_hotkey("hotkey_auto_battle", "v"))
        return True
    # 扩展玩法的常驻 HUD 左上角只有“战斗”或“事件”，全屏和局部 OCR 可能各读到一次。
    if frame.has("状态效果", area=(1610, 150, 1910, 315), contains=True):
        title = room_label(frame, "自我认知", "战斗", "精英", "首领", "事件", "遭遇", "奖励", "休整", "交易",
                           "事件·异常", "事件·虫群", "战斗·虫群", "事件异常",
                           "空白", "冒险", "虫群", "首领·虫群", "虫群·首领", "命途狭间")
        if title:
            name = title.text.strip("·。，,")
            return _field(frame, "事件" if name.startswith("事件") else name.split("·")[0], goal, mode)
        # 林木纹理有时会被合并到“事件”后面。只向已显示名称的装置靠近。
        if (frame.has("事件", area=(0, 0, 230, 65), contains=True)
                and frame.has("觐见装置", "勤见装置", area=(0, 115, 1660, 495))):
            return _field(frame, "事件", goal, mode)
    if frame.has("事件", area=_TITLE):
        return _event(frame, goal)
    header = "".join(l.text for l in sorted(frame.texts((0, 10, 710, 85)), key=lambda l: l.point[0]))
    room = _FIELD.search(header)
    return _field(frame, room[1], goal, mode) if room else False
