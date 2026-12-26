"""扩展装置入口、开局和局内页面分发。"""
import re
import time
from collections import deque

from module.logger import log
from tasks.base.universe_expansion import select_expansion, selected_expansion
from . import board, catalog, party, rewards, rooms
from .actions import Intervention, check, click, drag, key, observe, sleep
from .goals import GOLD, SWARM

TITLE = (30, 12, 460, 124)
BOTTOM = (1050, 835, 1910, 1060)
DICE_GROUPS = (("行者共生", "超距信标", "扑满推演"), ("事件推演", "战斗推演", "追猎"),
               ("倒计时", "琥珀障壁", "数据膨胀"), ("投资出售", "奇物推演", "公司时刻"))


def enter(frame, mode, ledger=None):
    from module.screen import screen

    if not frame.has("扩展装置", area=TITLE):
        screen.change_to("universe_expansion")
        frame = observe()
    if ledger is not None and frame.has("扩展装置", area=TITLE):
        _guard(frame, mode, ledger)
        if press(frame, "图鉴", area=(520, 942, 742, 1050)):
            sleep(1.3)
            frame = observe()
            if not catalog.overview(frame):
                raise Intervention("无法确认模拟宇宙图鉴总览，请检查游戏画面。")
            frame = catalog.audit(frame, ledger)
            if not frame.has("扩展装置", area=TITLE):
                raise Intervention("核对图鉴后未返回扩展装置，请检查游戏画面。")
    frame = select_expansion(
        frame, mode, observe=observe, sleep=sleep, check=check,
        swipe=lambda a, b: drag(a[0]*1920, a[1]*1080, b[0]*1920, b[1]*1080))
    if selected_expansion(frame) != mode:
        raise Intervention("未选中指定扩展玩法，已停止。")
    click(1270, 570)
    for _ in range(10):
        sleep(.7)
        frame = observe()
        if frame.has(mode, area=TITLE, contains=True):
            return frame
    raise Intervention(f"无法确认已进入{mode}，请检查是否已解锁或有其他模式的存档。")


def press(frame, *names, area=BOTTOM):
    button = frame.find(*names, area=area)
    if button:
        click(*button.point)
        return True
    return False


def difficulty(frame):
    for item in frame.texts((1140, 75, 1910, 220)):
        match = re.search(r"难度([IVⅠⅡⅢⅣⅤ1-5一二三四五]+)", item.text)
        if match:
            for labels in (("I", "II", "III", "IV", "V"), "ⅠⅡⅢⅣⅤ", "12345", "一二三四五"):
                if match[1] in labels:
                    return labels.index(match[1]) + 1
    return 0


def setup(frame, mode, goal):
    """一次只在已确认页面点一个目标，等下一帧决定是否继续。"""
    if (frame.has(mode, area=TITLE, contains=True) and frame.has("探索进度", area=BOTTOM, contains=True)
            and frame.has("结束并结算", area=BOTTOM)):
        return press(frame, "继续进度", "继续探索", area=(1540, 912, 1900, 1020))
    if frame.has(mode, area=TITLE, contains=True) and frame.has("下载初始角色", area=BOTTOM):
        chosen = difficulty(frame)
        wanted = goal["difficulty"]
        if not chosen and not goal.get("challenge"):
            return False
        if chosen and chosen != wanted:
            if goal.get("tried_difficulty"):
                raise Intervention(f"未能选中难度 {wanted}，请核实解锁状态。")
            goal["tried_difficulty"] = True
            # 选中项的红色底会盖住数字。可用相邻两项交叉核实间距和位置。
            levels = [frame.find(num, roman, area=(60, 90, 205, 910))
                      for num, roman in zip(("I", "II", "III", "IV", "V"), "ⅠⅡⅢⅣⅤ")]
            positions = [(row.point[0], row.point[1]+(wanted-i)*108)
                         for i, row in enumerate(levels, 1) if row]
            if positions and (levels[chosen-1] or levels[wanted-1] or len(positions) >= 2):
                x, y = positions[0]
                if 95 < y < 890 and all(abs(px-x) <= 8 and abs(py-y) <= 12 for px, py in positions):
                    return click(x, y)
            raise Intervention("无法定位难度选项，保留当前选择。")
        if frame.has("未解锁", "尚未解锁", area=BOTTOM, contains=True):
            raise Intervention("目标难度还未解锁，请选择已开放的难度继续。")
        if goal.get("challenge"):
            from .challenge import select_challenge
            if select_challenge(frame, goal):
                return True
        return press(frame, "下载初始角色")
    if frame.has("命途", area=TITLE):
        if frame.has("请选择想要踏上的命途", "选择命途", area=(430, 60, 1480, 250), contains=True):
            if press(frame, goal["path"], area=(45, 420, 1880, 855)):
                return True
            if goal["path"] == "智识" and not goal.get("scrolled_path"):
                goal["scrolled_path"] = True
                return drag(1590, 567, 1030, 567)
            if any(phrase in goal.get("target", "") for phrase in ("命途测试", "远行", "进阶难题")):
                raise Intervention(f"目标命途「{goal['path']}」未出现，请核实解锁状态。")
            alternative = frame.find("巡猎", "毁灭", area=(45, 420, 1880, 855))
            if alternative:
                goal["path"] = alternative.text
                return click(*alternative.point)
            return False
        if frame.has("命途强化", "命途回响", "觐见之骰", contains=True):
            if mode == SWARM and frame.has("确认命途", area=BOTTOM):
                if (frame.has(goal["path"], area=(100, 775, 385, 895))
                        and frame.has(goal["path"], area=(395, 185, 875, 303))
                        and frame.has("骰面效果", area=(395, 420, 835, 560))):
                    return press(frame, "确认命途")
                return False
            if not frame.has(goal["path"], area=(100, 580, 380, 813)):
                return False
            return press(frame, "确认", "确定")
    if mode == GOLD and frame.has("骰面装配", area=TITLE):
        die = goal.get("die")
        if die and not frame.has(die, area=(770, 105, 1850, 190)):
            group = next((i for i, names in enumerate(DICE_GROUPS) if die in names), None)
            if group is not None and not goal.get("tried_tab"):
                goal["tried_tab"] = True
                return click(255+126*group, 152)
            row = frame.find(die, area=(150, 273, 745, 880))
            if row and not goal.get("tried_die"):
                goal["tried_die"] = True
                if not frame.has("未解锁", area=(150, row.point[1], 735, row.point[1]+130)):
                    return click(*row.point)
            if goal.get("challenge"):
                raise Intervention(f"目标骰「{die}」尚未选中，请检查解锁条件。")
            log.info(f"本轮未能选中「{die}」，使用已装备的骰子继续解锁。")
        return press(frame, "确认")
    if party.download_page(frame, mode):
        if not all(party.occupied(frame, x) for x in party.SLOTS):
            raise Intervention("初始队伍还未选满四人。请在下载角色页选好队伍，保留该页后重新运行。")
        return press(frame, "启动「模拟宇宙」")
    return False


def _final_boss_info(frame, mode):
    if mode == SWARM:
        return (frame.has("首领·虫群", "虫群·首领", area=(0, 0, 460, 70))
                and frame.has("击败第一位面首领时获得", area=(1140, 250, 1580, 385))
                and frame.has("击败第二位面首领时获得", area=(1140, 440, 1580, 580))
                and frame.has("虫群·真蛰虫", area=(285, 670, 750, 795), contains=True)
                and frame.has("确认", area=(1210, 675, 1580, 795))
                and not frame.has("取消", "消耗", "放弃", "结算", "购买", contains=True))
    return (mode == GOLD and frame.has("首领", area=(0, 0, 460, 70))
            and frame.has("弱化效果", area=(660, 260, 1100, 410))
            and frame.has("在第三位面【首领】区域挑战首领", area=(680, 310, 1550, 640), contains=True)
            and frame.has("回响推演", area=(680, 400, 1530, 640), contains=True)
            and frame.has("弱点", area=(775, 670, 1040, 795))
            and frame.has("确认", area=(1210, 675, 1580, 795))
            and not frame.has("取消", "消耗", "放弃", "结算", "购买", contains=True))


def step(frame, mode, goal):
    if frame.has("消耗开拓力", "消耗星琼", "是否覆盖", "是否放弃", "是否重置", "使用沉浸器",
                 area=(300, 220, 1640, 865), contains=True):
        raise Intervention("遇到资源消耗或放弃进度的提示，已保留画面。")
    if frame.has(SWARM if mode == GOLD else GOLD, area=TITLE, contains=True):
        raise Intervention("当前玩法与指定的扩展不同，已停止。")
    if _final_boss_info(frame, mode):
        return press(frame, "确认", area=(1210, 675, 1580, 795))
    if press(frame, "点击空白处关闭", "点击任意处关闭", area=(380, 600, 1550, 1080)):
        return True
    if setup(frame, mode, goal):
        return True
    if frame.has("选择祝福", area=TITLE) and frame.has("可选择对应的命途回响", contains=True):
        click(960, 480)
        sleep(.55)
        current = observe()
        if current.has("选择祝福", area=TITLE) and current.has("可选择对应的命途回响", contains=True):
            press(current, "确认")
        return True
    if (frame.has("觐见装置", area=(350, 105, 1550, 560))
            and frame.has("勤见装置", area=(1150, 555, 1560, 689))
            and not frame.has("冒险", area=(1130, 540, 1650, 720), contains=True)
            and frame.has("状态效果", contains=True)):
        return key("f")
    return board.step(frame, mode, goal) or rooms.step(frame, mode, goal)


class Watchdog:
    """排除延迟、UID、飘字及识别抖动。重复点击和等待自动战斗各自有上限。"""

    def __init__(self):
        self.recent = deque(maxlen=36)
        self.battle_start = None
        self.field = False

    def inspect(self, frame):
        dialogue = frame.has("事件", area=TITLE) and not frame.has("状态效果", contains=True)
        if frame.battle and not dialogue:
            if self.battle_start is None:
                self.battle_start = time.monotonic()
            if time.monotonic() - self.battle_start >= 600:
                raise Intervention("单场战斗已超过 10 分钟，请检查自动战斗或队伍状态。")
            self.recent.clear()
            return
        self.battle_start = None
        field = frame.has("状态效果", area=(1610, 150, 1910, 315), contains=True)
        if self.field != field:
            self.recent.clear()
            self.field = field
        if field:
            labels = frame.texts((0, 0, 470, 80))
        elif dialogue:
            labels = frame.texts((1080, 170, 1900, 985))
        else:
            labels = frame.texts((10, 10, 1840, 1035))
        # 中文双字片段相似时视作同一页面，单行识别错字不重置计数。
        signature = {text[i:i+2] for label in labels
                     for text in re.findall(r"[\u4e00-\u9fff]{2,}", label.text) for i in range(len(text)-1)}
        if signature:
            repeats = sum(len(prev & signature) >= .72 * max(len(prev), len(signature)) for prev in self.recent)
            limit = 32 if field else 15 if frame.has("难题等级", contains=True) else 10
            if repeats >= limit:
                raise Intervention("同一画面反复出现，已停止重复操作。请处理当前画面后继续。")
            self.recent.append(signature)


def _guard(frame, mode, ledger):
    if not ledger.account_matches(frame):
        raise Intervention("当前画面与指定账号不符，已停止操作。")
    if frame.has("快捷结束并结算", "无法进入新关卡", "正在进行中的存档", contains=True):
        raise Intervention("另一种玩法有进行中的存档，已保留进度。请先继续原玩法并完成本局。")
    if frame.has(SWARM if mode == GOLD else GOLD, "不可知域", "差分宇宙", area=TITLE, contains=True):
        raise Intervention("正在另一种玩法中，已保留现场。请先暂离或返回扩展装置。")
    if frame.has("消耗开拓力", "消耗星琼", "是否覆盖", "是否放弃", "是否重置", "使用沉浸器",
                 "覆盖存档", "放弃当前", "结束当前探索", "使用燃料", "古老梦华", "确认购买",
                 area=(300, 220, 1640, 865), contains=True):
        raise Intervention("遇到资源消耗或放弃进度的提示，已保留画面。")


def _empty_effect_prompt(frame):
    body = frame.texts((300, 220, 1640, 865))
    return (len(body) == 4 and frame.has("提示", area=(850, 380, 1060, 450))
            and frame.has("是否放弃本次骰面效果选择，并获取10宇宙碎片？",
                          "是否放弃本次骰面效果选择,并获取10宇宙碎片?",
                          area=(680, 470, 1250, 580))
            and frame.has("取消", area=(600, 620, 910, 725))
            and frame.has("确认", area=(1020, 620, 1350, 725)))


def _party_matches(frame, party):
    def name(text):
        cleaned = re.sub(r"[·•?？★☆\s]", "", text)
        return "绯英" if cleaned == "排英" else cleaned
    rows = [frame.texts((1580, y-28, 1798, y+28)) for y in (321, 414, 508, 601)]
    seen = {name(label.text) for row in rows for label in row}
    expected = {name(member) for member in party}
    if all(rows) and expected <= seen:
        return True
    if len(expected - seen) > 1 or sum(bool(row) for row in rows) < 3:
        return False
    if not getattr(frame, "ocr_read", False):
        return False
    from module.ocr import ocr
    for row, y in zip(rows, (321, 414, 508, 601)):
        if any(name(label.text) in expected for label in row):
            continue
        labels = ocr.recognize_multi_lines(frame.crop((1570, y-28, 1780, y+24))) or []
        seen.update(name(text) for _, (text, confidence) in labels if confidence >= .5)
    # 爻光名字的第一个字在队伍栏经常漏读，仅在另外三人都匹配时接受此特例。
    return expected <= seen or (expected - seen == {"爻光"} and "光" in seen)


def _check_party(frame, ledger):
    if not ledger.party:
        return frame
    if party.download_page(frame, ledger.mode):
        return party.prepare(frame, ledger)
    if not frame.has("状态效果", area=(1610, 150, 1910, 315), contains=True):
        return frame
    for attempt in range(4):
        if (ledger.account_matches(frame) and frame.has("状态效果", area=(1610, 150, 1910, 315), contains=True)
                and _party_matches(frame, ledger.party)):
            return frame
        if attempt < 3:
            sleep(.4)
            frame = observe()
    raise Intervention("无法核实指定的四人队伍，已停止移动。请检查队伍中是否有" + "、".join(ledger.party))


def _resume(mode, ledger):
    frame = observe()
    other = SWARM if mode == GOLD else GOLD
    if (ledger.account_matches(frame) and frame.has(other, area=TITLE)
            and frame.has("规则说明", area=(1480, 15, 1900, 155))
            and frame.has("下载初始角色", area=BOTTOM)
            and not frame.has("继续进度", "结算", "确认", "取消", "是否", contains=True)):
        # 仅在尚未开局的难度页切换玩法。两次返回都要求核实目的页。
        _guard(frame, other, ledger)
        key("esc")
        sleep(1.3)
        frame = observe()
        _guard(frame, other, ledger)
        if not rewards.is_home(frame, other) or not frame.has("开始探索", area=(700, 650, 1220, 930)):
            raise Intervention("未确认可安全切换玩法，已保留当前进度。")
        key("esc")
        sleep(1.3)
        frame = observe()
        if not frame.has("扩展装置", area=TITLE):
            raise Intervention("未返回扩展装置，已停止切换玩法。")
    if ledger.account_matches(frame) and (_empty_effect_prompt(frame) or rooms.discard_prompt(frame)):
        # 弹窗会盖住玩法名。接续时先取消，再重新核实模式和可用目标。
        press(frame, "取消", area=(600, 620, 910, 725))
        sleep(1)
        frame = observe()
    if (frame.has("快捷结束并结算", area=(500, 630, 1010, 810))
            and frame.has("无法进入新关卡", area=(400, 420, 1500, 620), contains=True)
            and ledger.account_matches(frame)):
        key("esc")
        sleep(1)
        frame = observe()
    _guard(frame, mode, ledger)
    if _final_boss_info(frame, mode):
        return frame
    if any(catalog._detail(frame, name) for name in catalog.CARDS):
        key("esc")
        sleep(1)
        frame = observe()
        if not catalog.overview(frame):
            raise Intervention("未能从图鉴详情返回总览。")
    catalog_checked = catalog.overview(frame)
    if catalog_checked:
        frame = catalog.audit(frame, ledger)
    elif not frame.has("扩展装置", area=TITLE):
        frame = rewards.audit_catalog(frame, ledger)
    if rewards._page(frame, mode) in ("行者之道", "觐见行迹", "寰宇蝗灾章节", "章节",
                                      "难题", "测试", "秘闻", "秘闻奖励", "骰面图鉴", "奖励一览",
                                      "章节收集奖励", "节点详情", "行者之道·远行"):
        ledger.observe(frame)
        return rewards._return(frame, mode, ledger)
    if frame.has("状态效果", area=(1610, 150, 1910, 315), contains=True):
        frame = _check_party(frame, ledger)
        key("esc")
        sleep(1.2)
        frame = observe()
        _guard(frame, mode, ledger)
    if rewards.is_home(frame, mode):
        return frame
    if frame.has(mode, contains=True) and frame.has("暂离", "暂离并保存", "继续探索"):
        key("esc")
        sleep(1)
        return observe()
    if frame.has(mode, area=TITLE, contains=True) or ledger.resume_matches(frame):
        return frame
    if (frame.has("战斗", "精英", "事件", "暂离", "倒计时", "回合倒计时", "确认效果", "首领区域",
                  "快速投掷", "命途", "选择祝福", "选择奇物", "进入位面", "状态效果") or frame.battle):
        raise Intervention("尚未核实本局玩法，请先打开带玩法名称的页面或暂离并保存。")
    return enter(frame, mode, None if catalog_checked else ledger)


def explore(mode, ledger):
    frame = _resume(mode, ledger)
    goal = ledger.goal()
    watchdog = Watchdog()
    unknown = 0
    won = lost = False
    verified = False
    for _ in range(4000):
        check()
        if (goal.pop("_skip_empty_effect", False) and ledger.account_matches(frame)
                and _empty_effect_prompt(frame)):
            press(frame, "确认", area=(1020, 620, 1350, 725))
            sleep(1)
            frame = observe()
            continue
        _guard(frame, mode, ledger)
        if ledger.party and (not verified or party.download_page(frame, mode)):
            frame = _check_party(frame, ledger)
            _guard(frame, mode, ledger)
            verified = frame.has("状态效果", area=(1610, 150, 1910, 315), contains=True)
        if rewards.is_home(frame, mode):
            if won or lost:
                ledger.finish_run(won and not lost)
                if won and not lost and frame.has("规则说明", area=(1480, 15, 1900, 155)):
                    key("esc")
                    sleep(1.2)
                    frame = observe()
                    if not frame.has("扩展装置", area=TITLE):
                        raise Intervention("本局结束后未返回扩展装置，请检查图鉴入口。")
                    frame = enter(frame, mode, ledger)
            frame = rewards.audit(frame, mode, ledger)
            _guard(frame, mode, ledger)
            log.info(ledger.summary())
            if ledger.complete():
                return True
            goal = ledger.goal()
            log.info(f"{mode} 本轮计划：{goal['target']}，命途「{goal['path']}」")
            if not press(frame, "开始探索", "继续探索", "继续进度", area=(700, 635, 1220, 936)):
                raise Intervention("未识别到开始或继续探索按钮。")
            won = lost = False
            verified = False
            watchdog = Watchdog()
            unknown = 0
            for _ in range(8):
                sleep(.65)
                frame = observe()
                _guard(frame, mode, ledger)
                if not rewards.is_home(frame, mode):
                    break
            else:
                raise Intervention("点击开始探索后仍停在主页，请检查存档及解锁状态。")
            continue
        if frame.has("挑战成功", "探索成功", "通关成功", area=(410, 30, 1530, 565)):
            won = True
        if frame.has("战斗失败", "挑战失败", "探索失败", area=(410, 30, 1530, 565)):
            lost = True
        if not frame.battle:
            ledger.observe(frame)
        try:
            watchdog.inspect(frame)
            handled = step(frame, mode, goal)
        except Intervention:
            ledger.checkpoint(frame)
            raise
        if handled:
            unknown = 0
        else:
            unknown += 1
            if unknown >= 10:
                ledger.checkpoint(frame)
                raise Intervention("未识别到可继续的操作，保留当前画面，请检查本次运行记录。")
        sleep(1.5 if frame.battle else .75)
        frame = observe()
    raise Intervention("达到本轮操作次数上限，未确认已领完。")
