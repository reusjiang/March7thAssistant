"""扩展装置入口、开局和局内页面分发。"""
import re
import time
from collections import deque

from module.logger import log
from tasks.base.universe_expansion import select_expansion, selected_expansion
from . import audience, board, catalog, party, revival, rewards, rooms, shop
from .actions import Intervention, check, click, drag, key, observe, sleep
from .goals import DICE_GROUPS, GOLD, SWARM, SWARM_PATHS

TITLE = (30, 12, 460, 124)
BOTTOM = (1050, 835, 1910, 1060)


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
            if (mode == SWARM and frame.has("首次通关奖励", area=(1160, 214, 1510, 281))
                    and frame.has("通关可获得积分", area=(1160, 135, 1710, 193), contains=True)
                    and 1 <= wanted <= 5):
                # PC 布局，左侧罗马数字可能被选中底色遮挡。下一帧仍须核实右侧标题。
                return click(127, 178 + (wanted - 1) * 108)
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
            if "有机情绪大发展时代" in goal.get("target", ""):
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
            # 等级、弱点和第一个属性图标有时会合并成「等级95弱点@」。
            and any(re.fullmatch(r"(?:等级[0-9]{1,3})?弱点@?", row.text)
                    for row in frame.texts((775, 670, 1040, 795)))
            and frame.has("确认", area=(1210, 675, 1580, 795))
            and not frame.has("取消", "消耗", "放弃", "结算", "购买", contains=True))


def step(frame, mode, goal):
    if frame.has("消耗开拓力", "消耗星琼", "是否覆盖", "是否放弃", "是否重置", "使用沉浸器",
                 area=(300, 220, 1640, 865), contains=True):
        raise Intervention("遇到资源消耗或放弃进度的提示，已保留画面。")
    if frame.has(SWARM if mode == GOLD else GOLD, area=TITLE, contains=True):
        raise Intervention("当前玩法与指定的扩展不同，已停止。")
    if (mode == SWARM and goal.get("shop_enabled") and frame.has(SWARM, area=TITLE)
            and frame.has("事件", area=TITLE) and frame.has("休息区", area=(120, 850, 480, 985))
            and frame.has("黑塔", area=rooms._EVENT_BOX) and frame.has("打开强化界面。", area=rooms._EVENT_BOX)):
        option = "下次吧。" if goal.get("leaving_shop") else "打开强化界面。"
        return press(frame, option, area=rooms._EVENT_BOX)
    if mode == SWARM and goal.get("shop_enabled") and shop.rest_menu(frame):
        return shop.rest_step(frame, goal)
    if mode == SWARM and _blessing_vendor(frame):
        if goal.get("leaving_shop") or goal.get("shop_enabled") is False:
            leave = frame.find("离开", area=(1320, 600, 1880, 990), contains=True)
            return bool(leave) and click(*leave.point)
        button = frame.find("打开祝福商店", area=(1320, 590, 1870, 910), contains=True)
        if button:
            goal["shop_visited"] = True
            goal["merchant"] = "螺丝咕姆"
            log.info("查看螺丝咕姆的祝福商店")
            return click(*button.point)
        return False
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
    # 蝗灾的装置统一由区域逻辑核对交互键、名称及受保护选项。
    if (mode == GOLD and frame.has("觐见装置", area=(350, 105, 1550, 560))
            and frame.has("勤见装置", area=(1150, 555, 1560, 689))
            and not frame.has("冒险", area=(1130, 540, 1650, 720), contains=True)
            and frame.has("状态效果", contains=True)):
        return key("f")
    return board.step(frame, mode, goal) or rooms.step(frame, mode, goal)


class Watchdog:
    """排除延迟、UID、飘字及识别抖动。重复点击和等待自动战斗各自有上限。"""

    def __init__(self, mode=None):
        self.mode = mode
        self.recent = deque(maxlen=36)
        self.battle_start = None
        self.field = False
        self.exit_heights = deque(maxlen=4)
        self.extra_checks = 0

    def inspect(self, frame):
        dialogue = frame.has("事件", area=TITLE) and not frame.has("状态效果", contains=True)
        if frame.battle and not dialogue:
            if self.battle_start is None:
                self.battle_start = time.monotonic()
            if time.monotonic() - self.battle_start >= 600:
                raise Intervention("单场战斗已超过 10 分钟，请检查自动战斗或队伍状态。")
            self.recent.clear()
            self.field = False
            return
        self.battle_start = None
        field = frame.has("状态效果", area=(1610, 150, 1910, 315), contains=True)
        if self.field != field:
            self.recent.clear()
            self.field = field
            self.exit_heights.clear()
            self.extra_checks = 6
        if field:
            labels = frame.texts((0, 0, 470, 80))
            if self.mode == SWARM:
                marker = frame.find("觐见装置", "勤见装置", area=(850, 115, 1071, 525))
                if marker:
                    self.exit_heights.append(marker.point[1])
                else:
                    self.exit_heights.clear()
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
                if not field or not _reentry_room(frame) or rooms._locked(frame):
                    raise Intervention("同一画面反复出现，已停止重复操作。请处理当前画面后继续。")
                # 搜索可能已用完步数。正前方的装置名随靠近持续上移时，最多额外检查六帧。
                ys = self.exit_heights
                approaching = len(ys) == 4 and ys[0] >= ys[1] >= ys[2] >= ys[3] and ys[0] - ys[3] >= 6
                if not self.extra_checks or not approaching:
                    raise rooms.ExitBlocked("在同一区域反复寻路，已停止移动。")
                self.extra_checks -= 1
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
            and any(re.fullmatch(r"是否放弃本次[骰般]面效果选择[，,]并获取10宇宙碎片[？?]", row.text)
                    for row in frame.texts((680, 470, 1250, 580)))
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
    if len(expected - seen) > 2 or sum(bool(row) for row in rows) < 2:
        return False
    if not getattr(frame, "ocr_read", False):
        return False
    from module.ocr import ocr
    for row, y in zip(rows, (321, 414, 508, 601)):
        if any(name(label.text) in expected for label in row):
            continue
        import cv2
        patch = frame.crop((1570, y-28, 1780, y+24))
        labels = ocr.recognize_multi_lines(cv2.resize(patch, None, fx=2, fy=2)) or []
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


def _swarm_plane_intro(frame):
    return (frame.has("第一位面", "第二位面", "第三位面", area=(780, 648, 1140, 737))
            and frame.has("点击空白处关闭", area=(670, 810, 1250, 960))
            and not frame.has("确认", "取消", "结算", contains=True))


def _swarm_loading(frame):
    if frame.has("新位面写入中", area=(660, 815, 1260, 960), contains=True):
        return True
    # 确认命途后的黑底金色图标偶尔被读成“品”。排除底部 UID 和图标内的单字，
    # 只在其余画面没有文字且几乎全黑时复用位面加载的有界等待。
    if any(len(s.text) > 1 or abs(s.point[0] - 960) > 65 or abs(s.point[1] - 540) > 65
           for s in frame.texts((0, 0, 1920, 1030))):
        return False
    background = frame.crop((80, 60, 1840, 1020))[::16, ::16]
    icon = frame.crop((900, 480, 1020, 600))
    return (background < 40).mean() > .98 and (icon.min(axis=2) > 100).sum() > 500


def _blessing_vendor(frame):
    return (frame.has("螺丝咕姆祝福商店", area=(120, 820, 820, 1005), contains=True)
            and frame.has("离开", area=(1320, 600, 1880, 990), contains=True)
            and not frame.has("星琼", "开拓力", "购买", "古老梦华", "确认消费", contains=True))


def _pot_challenge(frame):
    return (frame.has("险", area=(0, 0, 230, 70), contains=True)
            and frame.has("敲罐子挑战", area=(680, 300, 1280, 560), contains=True)
            and frame.has("击破", area=(680, 390, 1580, 670), contains=True)
            and frame.has("点击空白处关闭", area=(660, 700, 1260, 940))
            and not frame.has("取消", "确认", "结算", contains=True))


def _swarm_interrupted(frame):
    """虚无狭间会直接显示探索中断报告。和「暂离」或普通剧情区分开。"""
    return (frame.has("来自黑塔的分析报告", area=(635, 165, 1400, 300))
            and frame.has("探索中断", area=(290, 495, 590, 593))
            and frame.has(SWARM, area=(290, 595, 590, 655))
            and frame.has("点击空白处继续", area=(550, 730, 1370, 1080)))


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
        effect = (400, 330, 895, 805)
        if (mode == SWARM and frame.has("选择生效目标", area=board.PHASE)
                and (frame.has("毁灭·焦土征服", area=effect, contains=True)
                     or (frame.has("记忆", area=effect, contains=True)
                         and frame.has("复制", area=effect, contains=True)
                         and frame.has("首领", area=effect, contains=True)))
                and frame.has("生效中", area=effect)
                and frame.has("没有符合条件的目标", area=board.SELECTION)):
            _guard(frame, mode, ledger)
            return frame
    if (frame.has("快捷结束并结算", area=(500, 630, 1010, 810))
            and frame.has("无法进入新关卡", area=(400, 420, 1500, 620), contains=True)
            and ledger.account_matches(frame)):
        key("esc")
        sleep(1)
        frame = observe()
    _guard(frame, mode, ledger)
    if mode == SWARM and _pot_challenge(frame):
        return frame
    if mode == SWARM and (_swarm_plane_intro(frame) or _blessing_vendor(frame) or shop.catalog(frame)
                          or _swarm_interrupted(frame)):
        return frame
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
                                      "章节收集奖励", "章节条件", "节点详情", "行者之道·远行"):
        ledger.observe(frame)
        return rewards._return(frame, mode, ledger)
    if frame.has("状态效果", area=(1610, 150, 1910, 315), contains=True):
        # 大世界也有“状态效果”，但左上角的手机入口只在局外出现。
        # 从这里前往扩展装置，指定队伍在下载角色和局内移动前核实。
        if (mode == SWARM and not frame.battle
                and frame.match("./assets/images/screen/main.png", (0, 35, 105, 136), .92)):
            return enter(frame, mode, None if catalog_checked else ledger)
        frame = _check_party(frame, ledger)
        key("esc")
        sleep(1.2)
        frame = observe()
        _guard(frame, mode, ledger)
    if mode == SWARM and frame.has(SWARM, contains=True) and frame.has("暂离") and difficulty(frame):
        ledger.swarm_level = difficulty(frame)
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


def _reentry_room(frame):
    return rooms.room_label(frame, "战斗", "精英", "休整", "事件", "首领", "空白", "奖励", "事件·虫群", "战斗·虫群")


def _reenter_swarm(ledger):
    """只从已核实的区域暂离，沿进行中的同一存档回到区域入口。"""
    start = time.monotonic()
    frame = observe()
    _guard(frame, SWARM, ledger)
    room = _reentry_room(frame)
    if (frame.battle or not room
            or not frame.has("状态效果", area=(1610, 150, 1910, 315), contains=True)
            or frame.interaction_ready or rooms._locked(frame)):
        raise Intervention("当前不是可安全暂离的区域，已保留进度。")
    _check_party(frame, ledger)
    key("esc")
    sleep(1.3)
    frame = observe()
    _guard(frame, SWARM, ledger)
    level = difficulty(frame)
    if not (level and frame.has(SWARM, area=(1220, 20, 1810, 95), contains=True)
            and frame.has("结束并结算", area=(1220, 890, 1810, 1010))
            and frame.has("探索进度") and press(frame, "暂离", area=(1220, 748, 1810, 875))):
        raise Intervention("未确认寰宇蝗灾暂离按钮，保留当前进度。")
    log.info(f"暂离寰宇蝗灾难度{level}，尝试从区域入口重新寻路。")
    for _ in range(12):
        sleep(1)
        frame = observe()
        _guard(frame, SWARM, ledger)
        if (frame.has("黑塔的办公室", area=TITLE, contains=True)
                and frame.has("模拟宇宙", area=(1100, 540, 1550, 695), contains=True)):
            key("f")
            break
    else:
        raise Intervention("暂离后未找到模拟宇宙入口，存档已保留。")
    sleep(2.5)
    frame = observe()
    _guard(frame, SWARM, ledger)
    if not (frame.has("扩展装置", area=TITLE) and frame.has("进行中", area=(690, 407, 1110, 605))
            and selected_expansion(frame) == SWARM):
        raise Intervention("未核实进行中的寰宇蝗灾存档。")
    frame = enter(frame, SWARM)
    _guard(frame, SWARM, ledger)
    if rewards.is_home(frame, SWARM) and press(frame, "继续探索", "继续进度", "开始探索", area=(700, 635, 1220, 936)):
        sleep(1.7)
        frame = observe()
        _guard(frame, SWARM, ledger)
    if not (frame.has("结束并结算") and frame.has(SWARM, area=TITLE, contains=True)
            and difficulty(frame) in (0, level)
            and press(frame, "继续进度", "继续探索", area=(1540, 912, 1900, 1020))):
        raise Intervention("未核实原存档的继续进度按钮，已停止。")
    for _ in range(12):
        sleep(1)
        frame = observe()
        _guard(frame, SWARM, ledger)
        if (any(s.text.strip("·。，,") == room.text.strip("·。，,") for s in frame.texts((0, 0, 460, 70)))
                and frame.has("状态效果", area=(1610, 150, 1910, 315), contains=True)):
            frame = _check_party(frame, ledger)
            log.info(f"已返回{room.text}区域入口，暂离重进耗时 {time.monotonic() - start:.1f} 秒。")
            return frame
    raise Intervention("继续存档后未能核实当前区域。")


def _advance_from_entrance(frame, ledger):
    """重进后视角复位，可沿直路分段前进。遇到岔路、敌人或装置交还普通寻路。"""
    if not ledger.party:
        return frame
    route = [("w", 2.6), ("w", 2.1), ("w", 1.3)]
    for index, (direction, seconds) in enumerate(route):
        check()
        _guard(frame, SWARM, ledger)
        if (frame.battle or not frame.has("战斗", area=(0, 0, 460, 70))
                or not frame.has("状态效果", area=(1610, 150, 1910, 315), contains=True)
                or rooms._blocked(frame) or frame.interaction_ready or rooms._locked(frame)
                or rooms._enemy_direction(frame) or frame.has("装置", area=(0, 70, 1660, 750), contains=True)
                or frame.texts(rooms._PROMPT) or not _party_matches(frame, ledger.party)
                or audience.locate(frame) is not None):
            break
        if not rooms.hold(direction, seconds):
            break
        sleep(.25)
        frame = observe()
        if index == 2 and rooms._crate_corner(frame):
            log.info("重进后识别到仙舟箱子旁的恢复罐，退回路口后沿右侧通道寻找装置。")
            route.extend([("s", 1.58), ("d", 3.35), ("d", 2.7), ("d", .89)])
    return frame


def _no_goal(ledger):
    if ledger.complete():
        return True
    raise Intervention("暂无可自动推进的星琼目标，已停止开局。仍有奖励待核实，请检查进度和领取记录。")


def explore(mode, ledger):
    frame = _resume(mode, ledger)
    goal = ledger.goal() or {}
    if not goal and not rewards.is_home(frame, mode):
        log.info(ledger.summary())
        return _no_goal(ledger)
    actual_path = None
    watchdog = Watchdog(mode)
    unknown = 0
    won = lost = False
    verified = False
    last_area = ""
    reentered = False
    for _ in range(4000):
        check()
        if mode == SWARM and _swarm_loading(frame):
            for _ in range(35):
                sleep(1)
                frame = observe()
                _guard(frame, mode, ledger)
                if frame.labels and not _swarm_loading(frame):
                    break
            else:
                raise Intervention("等待新位面加载超时，已保留当前进度。")
            unknown = 0
            continue
        if goal.pop("_skip_empty_effect", False):
            for attempt in range(3):
                if ledger.account_matches(frame) and _empty_effect_prompt(frame):
                    if click(*frame.find("确认", area=(1020, 620, 1350, 725)).point):
                        sleep(1)
                        frame = observe()
                        break
                elif not frame.has("是否放弃本次骰面效果", contains=True):
                    break
                sleep(.5)
                frame = observe()
        _guard(frame, mode, ledger)
        if mode == SWARM and goal:
            level = getattr(ledger, "swarm_level", 0) or goal["difficulty"]
            goal["shop_enabled"] = shop.enabled(level, goal.get("target", ""))
            if slots := goal.pop("revive_requested", None):
                frame = revival.use(frame, slots, lambda current: _guard(current, mode, ledger))
                continue
            if shop.enhancement(frame) or shop.catalog(frame):
                if goal.get("leaving_shop"):
                    raise Intervention("未能离开商店，已停止重复操作。")
                goal["shop_visited"] = goal["leaving_shop"] = True
                if goal["shop_enabled"]:
                    action = shop.enhance if shop.enhancement(frame) else shop.buy
                    frame = action(frame, lambda current: _guard(current, mode, ledger))
                else:
                    key("esc")
                    sleep(1.2)
                    frame = observe()
                continue
        if mode == SWARM and _pot_challenge(frame):
            goal["pot_challenge"] = True
            goal.pop("pot_started", None)
            press(frame, "点击空白处关闭", area=(660, 700, 1260, 940))
            sleep(1.3)
            frame = observe()
            continue
        if ledger.party and (not verified or party.download_page(frame, mode)):
            frame = _check_party(frame, ledger)
            _guard(frame, mode, ledger)
            verified = frame.has("状态效果", area=(1610, 150, 1910, 315), contains=True)
        if rewards.is_home(frame, mode):
            if won or lost:
                if mode == SWARM and getattr(ledger, "swarm_level", 0) == 5 and actual_path:
                    ledger.finish_run(won and not lost, swarm_path=actual_path)
                else:
                    ledger.finish_run(won and not lost)
                actual_path = None
                ledger.swarm_level = 0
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
            if not goal:
                return _no_goal(ledger)
            log.info(f"{mode} 本轮计划：{goal['target']}，命途「{goal['path']}」")
            if not press(frame, "开始探索", "继续探索", "继续进度", area=(700, 635, 1220, 936)):
                raise Intervention("未识别到开始或继续探索按钮。")
            won = lost = False
            verified = False
            watchdog = Watchdog(mode)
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
        if mode == SWARM and not lost and _swarm_interrupted(frame):
            log.info("本次探索已中断，返回主页后核对章节，不计入通关。")
            lost = True
        if not frame.battle:
            ledger.observe(frame)
            if (frame.has(mode, area=TITLE) and frame.has("下载初始角色", area=BOTTOM)
                    and difficulty(frame) and frame.has("首次通关奖励", area=(1130, 200, 1800, 527))):
                if mode == SWARM:
                    ledger.swarm_level = difficulty(frame)
                plan = ledger.goal()
                if not plan:
                    log.info(ledger.summary())
                    return _no_goal(ledger)
                if plan["target"] != goal["target"] or not goal.get("checked_level"):
                    goal = plan
                    goal["checked_level"] = True
                    log.info(f"已核实首通奖励 {ledger.data['first_claims']}，本轮计划为{goal['target']}，命途「{goal['path']}」")
            if mode == SWARM and frame.has("状态效果", area=(1610, 150, 1910, 315), contains=True):
                area = next((label.text.strip("·。") for label in frame.texts((0, 0, 460, 70)) if len(label.text) >= 2), "")
                if area and area != last_area:
                    log.info(f"寰宇蝗灾进入区域「{area}」")
                    last_area = area
        try:
            if frame.has("选择移动目标", area=(640, 80, 1260, 190)):
                # 新区域重新判断桌面和路径，不能沿用上一区域的键盘探路次数。
                for name in tuple(goal):
                    if name.startswith(("exit_", "enemy_", "revive_")):
                        goal.pop(name)
                if mode == SWARM:
                    for label in frame.texts((420, 398, 870, 492)):
                        name = label.text.strip("【「[").split("·")[0]
                        if name in SWARM_PATHS and "·" in label.text:
                            actual_path = goal["path"] = name
                    if "rest_expected" in goal:
                        balance = shop.number(frame, (1670, 114, 1790, 173))
                        if balance == goal["rest_expected"]:
                            log.info(f"已核实休息区消费，棋盘余额 {balance} 宇宙碎片。")
                        else:
                            log.warning("未能在棋盘核实休息区消费后的余额，不重新支付。")
                    for name in ("shop_steps", "shop_misses", "shop_visited", "merchant", "leaving_shop",
                                 "pot_challenge", "pot_started",
                                 "rest_paid", "rest_expected", "rest_selected", "shop_exit_steps"):
                        goal.pop(name, None)
            watchdog.inspect(frame)
            handled = step(frame, mode, goal)
            if handled and frame.has("选择移动目标", "进入位面", area=(0, 0, 1920, 1030)):
                reentered = False
        except rooms.ExitBlocked:
            if mode != SWARM or reentered or not _reentry_room(frame):
                raise
            reentered = True
            frame = _advance_from_entrance(_reenter_swarm(ledger), ledger)
            watchdog = Watchdog(mode)
            unknown = 0
            for k in tuple(goal):
                if k.startswith(("exit_", "enemy_")):
                    goal.pop(k)
            continue
        except Intervention:
            ledger.checkpoint(frame)
            raise
        if handled:
            unknown = 0
        else:
            unknown += 1
            if unknown >= (25 if not frame.labels else 10):
                ledger.checkpoint(frame)
                raise Intervention("未识别到可继续的操作，保留当前画面，请检查本次运行记录。")
        sleep(.12 if goal.pop("exit_refresh", False) else 1.5 if frame.battle else .75)
        frame = observe()
    raise Intervention("达到本轮操作次数上限，未确认已领完星琼奖励。")
