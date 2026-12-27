"""模拟宇宙共享图鉴。区分图鉴总数、分栏解锁数与奖励领取状态。"""
import re

import cv2
import numpy as np

from tasks.weekly.unknowable_ui import template
from .actions import click, key, observe, sleep, Intervention
from .goals import _clean

CARDS = {
    "祝福图鉴": (636, 280, 950, 425),
    "事件图鉴": (1290, 280, 1620, 425),
    "奇物图鉴": (640, 600, 966, 730),
}
TITLE = (35, 20, 560, 126)
COUNTER = (1450, 25, 1825, 100)
ROW = (50, 180, 800, 254)
COUNT = re.compile(r"(?<!\d)(\d{1,3})/(\d{1,3})(?!\d)")
CLAIM_BUTTONS = ("领取", "一键领取", "全部领取", "领取全部")


def _safe(frame, ledger):
    if not ledger.account_matches(frame):
        raise Intervention("核对图鉴时发现账号不符，已停止操作。")
    if frame.has("取消", "确认购买", "消耗星琼", "消耗开拓力", "使用沉浸器", "是否覆盖", "是否放弃",
                 area=(300, 180, 1640, 900), contains=True):
        raise Intervention("核对图鉴时出现其他操作提示，已保留画面。")


def _wait(ledger, expected, message):
    for _ in range(6):
        sleep(.65)
        frame = observe()
        _safe(frame, ledger)
        if expected(frame):
            return frame
    raise Intervention(message)


def _count(text):
    matches = COUNT.findall(_clean(text))
    if len(matches) == 1:
        done, total = map(int, matches[0])
        if 0 <= done <= total and total > 1:
            return done, total


def overview(frame):
    return (frame.has("模拟宇宙图鉴", area=(600, 128, 1120, 258))
            and sum(frame.has(name[:2], area=area) for name, area in CARDS.items()) >= 2)


def read_counts(frame, ledger):
    if not ledger.account_matches(frame) or not overview(frame):
        return
    for name, area in CARDS.items():
        title = frame.find(name[:2], area=area)
        if not title:
            continue
        counts = {value for label in frame.texts(area) if 15 < label.point[1] - title.point[1] < 65
                  and (value := _count(label.text)) and value[1] >= 10}
        if len(counts) == 1:
            ledger._record(name, [*counts.pop(), False])
    ledger._save()


def _detail(frame, name):
    if not (frame.has("模拟宇宙", area=TITLE) and frame.has(name[:2], area=TITLE)):
        return None
    header = "".join(l.text for l in sorted(frame.texts(COUNTER), key=lambda l: l.point[0]))
    if header.startswith("已解锁"):
        return _count(header)


def _tabs(frame, name):
    """核对图标行与当前选中栏的白底线，确定一行控件完整存在后才允许切换。"""
    x, y, step = (137, 144, 100) if name == "事件图鉴" else (98, 168, 120)
    points = [(x + step*i, y) for i in range(9 if name == "祝福图鉴" else 5)]
    active = []
    for i, (cx, cy) in enumerate(points):
        icon = frame.crop((cx-21, cy-19, cx+21, cy+19))
        if not 200 <= np.count_nonzero(icon.min(axis=2) > 60) <= 1100:
            return (), None
        bar = frame.crop((cx-46, cy+18, cx+46, cy+26))
        if np.count_nonzero(bar.min(axis=2) > 180) > 170:
            active.append(i)
    return (points, active[0]) if len(active) == 1 else ((), None)


def _gift(frame, name):
    """识别分栏标题右端的礼盒，限制在该行内，避免误点图鉴条目。"""
    x, y = (534, 205) if name == "事件图鉴" else (1356, 226)
    area = (x-34, y-30, x+34, y+30)
    gray = cv2.cvtColor(frame.crop(area), cv2.COLOR_RGB2GRAY)
    sample = template("./assets/images/share/reward/quest/gift.png")
    if sample is None:
        return None
    icon = cv2.resize(cv2.cvtColor(sample, cv2.COLOR_BGR2GRAY), (28, 28))
    _, score, _, (left, top) = cv2.minMaxLoc(cv2.matchTemplate(gray, icon, cv2.TM_CCOEFF_NORMED))
    if score >= .76 and np.count_nonzero(gray > 175) >= 850:
        return area[0]+left+14, area[1]+top+14


def _panel(frame):
    return frame.has("收集奖励", "解锁奖励", "图鉴奖励", "进度奖励", "奖励一览",
                     area=(250, 90, 1620, 385), contains=True)


def _button_text(label):
    # 图鉴礼盒会把按钮末端的装饰识别成句点，仍要求完整按钮文案匹配。
    return re.sub(r"[.。．]$", "", label.text)


def _claim(frame, ledger):
    """只在已识别的收集奖励弹窗点击领取。按钮消失不能单独证明已领完。"""
    for _ in range(12):
        _safe(frame, ledger)
        if not _panel(frame):
            raise Intervention("未能核实当前弹窗是图鉴奖励列表。")
        button = next((label for label in frame.texts((985, 195, 1800, 1010))
                       if _button_text(label) in CLAIM_BUTTONS), None)
        if not button:
            break
        x, y = button.point
        area = (x-22, y-20, x+23, y+21)
        current = observe()
        _safe(current, ledger)
        if not _panel(current) or [_button_text(l) for l in current.texts(area)] != [_button_text(button)]:
            raise Intervention("图鉴奖励列表已变化，已停止领取。")
        click(x, y)
        for _ in range(8):
            sleep(.65)
            current = observe()
            _safe(current, ledger)
            if current.has("获得物品", "获得奖励", "获得道具", area=(560, 70, 1360, 459)):
                close = current.find("点击空白处关闭", "点击任意处关闭", area=(440, 650, 1480, 1070))
                if close:
                    click(*close.point)
                continue
            if _panel(current):
                break
        else:
            raise Intervention("领取后未返回图鉴奖励列表，请核实当前页面。")
        if (any(_button_text(l) == _button_text(button) for l in current.texts(area))
                and [_button_text(l) for l in current.texts((275, 90, 1800, 1010))]
                == [_button_text(l) for l in frame.texts((275, 90, 1800, 1010))]):
            raise Intervention("图鉴奖励列表未变化，已停止重复领取。")
        frame = current
    return (frame.has("全部已领取", "已全部领取", "已领完", area=(420, 180, 1800, 1020))
            and not any(_button_text(l) in (*CLAIM_BUTTONS, "可领取", "未领取", "待领取") for l in frame.texts()))


def _tab_title(line, name, mode):
    title = line[:COUNT.search(line).start()].rstrip("[(")
    kind = name[:2]
    if name == "祝福图鉴":
        return title if kind in title else ""
    # 详情页左上角已核实图鉴类型，分栏常常只显示「模拟宇宙：玩法名」。
    if title in (mode, f"模拟宇宙:{mode}", f"模拟宇宙{mode}"):
        return f"模拟宇宙:{mode}{kind}"
    if re.fullmatch(rf"(?:模拟宇宙:?)?(?:{mode}[:的]?{kind}|{kind}[:(]?{mode}\)?)(?:图鉴)?", title):
        return title
    return ""


def _visit_tabs(frame, name, ledger):
    points, active = _tabs(frame, name)
    counter = _detail(frame, name)
    if not (points and counter):
        return
    rows = ledger.data.setdefault("catalog", {}).setdefault(name, {})
    verified = set()
    # 祝福按命途分栏；事件和奇物第一栏是「全部」，只核对所选玩法的分栏。
    targets = range(len(points)) if name == "祝福图鉴" else (2, 3)
    for i in targets:
        if active != i:
            for attempt in range(3):
                if click(*points[i]) is not False:
                    break
                sleep(.8)
                frame = observe()
                _safe(frame, ledger)
                points, selected = _tabs(frame, name)
                if (_detail(frame, name) != counter or _panel(frame) or len(points) <= i
                        or selected not in (i, active)):
                    raise Intervention(f"「{name}」分栏在点击期间变化，已停止切换。")
                if selected == i:
                    break
            else:
                from module.logger import log
                log.warning(f"鼠标操作持续受阻，稍后再核对「{name}」剩余分栏。")
                return
            frame = _wait(ledger, lambda f: _detail(f, name) == counter and _tabs(f, name)[1] == i,
                          f"无法确认「{name}」分栏，已停止切换。")
            active = i
        line = _clean("".join(l.text for l in sorted(frame.texts(ROW), key=lambda l: l.point[0])))
        value = _count(line)
        if not value:
            continue
        title = _tab_title(line, name, ledger.mode)
        if not title:
            continue
        verified.add(title)
        done, total = value
        gift = _gift(frame, name)
        notified = False
        if gift:
            x, y = gift
            r, g, b = frame.crop((x+5, y-34, x+35, y-5)).transpose(2, 0, 1)
            notified = np.count_nonzero((r > 175) & (g < 120) & (b < 120)) >= 15
        if not notified and rows.get(title) == [done, total, True]:
            continue
        rows[title] = [done, total, False]
        if notified:
            ledger._record(name, [*counter, False], pending=True)
        ledger._save()
        if not gift or (not notified and done < total):
            continue
        click(*gift)
        panel = _wait(ledger, _panel, f"未识别到「{title}」的图鉴奖励弹窗，请核对游戏画面。")
        received = _claim(panel, ledger)
        key("esc")
        frame = _wait(ledger, lambda f: not _panel(f) and _detail(f, name) == counter and _tabs(f, name)[1] == i,
                      f"未能返回「{name}」分栏，请核对游戏画面。")
        rows[title] = [done, total, received]
        ledger._save()
    if (name == "祝福图鉴" and len(verified) == len(points)
            and sum(rows[title][1] for title in verified) == counter[1]
            and all(rows[title][0] == rows[title][1] and rows[title][2] for title in verified)
            and counter[0] == counter[1]):
        ledger._record(name, [*counter, True])
        ledger._save()


def audit(frame, ledger):
    if not overview(frame):
        return frame
    _safe(frame, ledger)
    read_counts(frame, ledger)
    for name, area in CARDS.items():
        card = frame.find(name[:2], area=area)
        if not card:
            continue
        click(*card.point)
        detail = _wait(ledger, lambda f: _detail(f, name), f"未能核实「{name}」详情页，已保留进度。")
        ledger._record(name, [*_detail(detail, name), False])
        ledger._save()
        _visit_tabs(detail, name, ledger)
        key("esc")
        frame = _wait(ledger, overview, "未能从图鉴详情返回总览，请核对游戏画面。")
        read_counts(frame, ledger)
    key("esc")
    return _wait(ledger, lambda f: f.has("模拟宇宙", "扩展装置", area=TITLE) and not overview(f),
                 "未能从图鉴总览返回模拟宇宙，请核对游戏画面。")
