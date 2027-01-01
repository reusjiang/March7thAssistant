"""模拟宇宙扩展的局外奖励核对。只在目标玩法的已知页面领取。"""

import numpy as np

from module.logger import log

from . import chapters
from .actions import Intervention, click, drag, key, observe, sleep
from .goals import (DICE, GOLD, GROUPS, INDEX, JADE_CHALLENGE, SWARM, TRAIL_REWARDS, _clean, catalog_page,
                    challenge_level, chapter_popup, chapter_rows, secret_rows, trail_detail, trail_nodes)


TITLE = (48, 18, 446, 127)
SIDE = (42, 202, 417, 790)
TAB = (450, 100, 1470, 190)
CATALOGS = ("图鉴", *INDEX)
ROW_REWARDS = ("章节收集奖励", "秘闻奖励", "测试", "难题")


def _verify_uid(frame, ledger):
    if not ledger.account_matches(frame):
        raise Intervention("画面上的 UID 与当前账号不符，已停止核对奖励。")


def is_home(frame, mode):
    return (frame.has(mode, area=TITLE, contains=True)
            and frame.has("开始探索", "继续探索", "继续进度", area=(700, 650, 1220, 930))
            and frame.has("玩法奖励", "自定义拼装", "觐见行迹", "行者之道", "解锁进度"))


def _page(frame, mode):
    if frame.has("取消", "确认购买", "覆盖存档", "消耗星琼", "消耗开拓力",
                 area=(420, 330, 1500, 830), contains=True):
        return ""
    # 「鲁珀特三世正在路上」的背景故事也有问句。只排除详情栏内的这一句。
    for row in frame.texts((420, 330, 1500, 830)):
        if "是否" in row.text:
            x, y = row.point
            if not (mode == SWARM and 1220 <= x <= 1450 and 475 <= y <= 535
                    and _clean(row.text) == "它是否已在路上?"
                    and frame.has("鲁珀特三世正在路上", area=(1190, 116, 1815, 252))
                    and trail_detail(frame)):
                return ""
    # 「践行方式」文字可能含「购买3个商品」，购买按钮仍需拦截。
    if frame.has("购买", area=(420, 330, 1500, 830)):
        return ""
    if frame.has(SWARM if mode == GOLD else GOLD, area=TITLE, contains=True):
        return ""
    if is_home(frame, mode):
        return "主页"
    if mode == SWARM and chapter_popup(frame):
        return "章节收集奖励"
    if mode == SWARM and chapters.detail_close(frame):
        return "章节条件"
    if mode == SWARM and trail_detail(frame):
        return "节点详情"
    if frame.has("购买", area=(420, 330, 1500, 830), contains=True):
        return ""
    if (mode == GOLD and frame.has("进度奖励", area=(400, 238, 730, 338))
            and frame.has("解锁所有秘闻", area=(417, 502, 815, 652), contains=True)):
        return "秘闻奖励"
    if (frame.has(mode, area=TITLE) and frame.has("解锁进度", area=(1440, 855, 1870, 1008), contains=True)
            and frame.has("/13" if mode == SWARM else "/28", area=(1440, 855, 1870, 1008), contains=True)):
        return "章节" if mode == SWARM else "秘闻"
    if page := catalog_page(frame, mode):
        return page
    if frame.has("扩展装置", area=TITLE) and frame.has("图鉴", area=(500, 950, 750, 1050)):
        return "模拟宇宙"
    if (frame.has("模拟宇宙", area=TITLE) and frame.has("图鉴", area=(32, 145, 1880, 1040))
            and frame.has("技能树", "扩展装置", "积分奖励") and not frame.has("不可知域", "差分宇宙", area=TITLE)):
        return "模拟宇宙"
    if frame.has(mode, area=TITLE, contains=True) and frame.has("奖励一览", "玩法奖励", area=TITLE):
        if mode == GOLD and frame.has("难题", area=TAB) and frame.has("测试", area=TAB):
            if frame.has("初级难题", "进阶难题", area=SIDE):
                return "难题"
            if frame.has("命途测试", "自定义", area=SIDE, contains=True):
                return "测试"
        if mode == SWARM:
            return "奖励一览"
    if mode == SWARM and frame.has("勤见行迹", "觐见行迹", "见行迹", area=TITLE) and frame.has(SWARM, area=TITLE):
        if (frame.has("行者之道", area=(70, 210, 270, 340))
                and (frame.has("点亮", area=(480, 155, 1410, 308), contains=True) or any(trail_nodes(frame)))):
            return "行者之道"
        return "觐见行迹"
    sections = (("骰面图鉴", "秘闻", "秘闻一览", "秘闻进度") if mode == GOLD else
                ("觐见行迹", "行者之道", "行者之道·远行", "寰宇蝗灾章节", "章节"))
    for section in sections:
        if frame.has(section, area=TITLE):
            return section
    return ""


def _arrive(mode, ledger, expected, *, node_reward=None):
    """识别到弹窗只关闭奖励展示。转场期间绝不连按 Esc。"""
    for _ in range(8):
        sleep(.55)
        frame = observe()
        _verify_uid(frame, ledger)
        if frame.has("获得物品", "获得奖励", "获得道具", area=(560, 75, 1360, 459)):
            close = frame.find("点击空白处关闭", "点击任意处关闭", area=(450, 690, 1460, 1070))
            if close:
                if node_reward:
                    log.info(f"行者之道「{node_reward}」额外奖励到账：" +
                             " ".join(l.text for l in frame.texts((300, 410, 1630, 710))))
                    ledger.record_trail_gift(node_reward)
                    node_reward = None
                click(*close.point)
            continue
        page = _page(frame, mode)
        if page and (not expected or page in expected):
            ledger.observe(frame)
            return frame
    raise Intervention(f"未能确认「{mode}」的奖励页面，请回到该玩法主页后继续。")


def _row_button(frame, page):
    """只领能确认对应星琼目标的行。侧栏同时显示多个分组，不能据此判断选中了哪组。"""
    if page in ("章节收集奖励", "秘闻奖励"):
        rows = chapter_rows(frame) if page == "章节收集奖励" else secret_rows(frame)
        for name, y in rows:
            button = frame.find("领取", "领取奖励", area=(1310, y - 27, 1495, y + 27))
            if button and 353 <= y <= 798:
                return name, button
        if page == "秘闻奖励":
            return "全部", frame.find("领取", area=(514, 721, 725, 823))
    else:
        for button in frame.texts((1650, 210, 1860, 1020)):
            if button.text != "领取":
                continue
            y = button.point[1]
            task = "".join(_clean(l.text) for l in frame.texts((447, y-40, 1340, y+41)))
            if page == "难题" and 1 <= (level := challenge_level(task)) <= JADE_CHALLENGE:
                return level, button
            if page == "测试" and "自定义" in task and "通关" in task and "折磨" not in task and "难题" not in task:
                if die := next((name for name in DICE if name in task), None):
                    return die, button
    return "", None


def _notified(frame, x, y):
    red, green, blue = frame.crop((x-14, y-14, x+15, y+15)).transpose(2, 0, 1)
    return np.count_nonzero((red > 160) & (green < 115) & (blue < 120)) >= 90


def _extra_gift(frame):
    """行者之道已完成节点的额外奖励只有圆形礼盒，没有「领取」文字。"""
    if not frame.has("额外奖励", area=(1220, 866, 1460, 940)) or not _notified(frame, 1848, 960):
        return False
    red, green, blue = frame.crop((1795, 955, 1853, 1013)).transpose(2, 0, 1)
    return (np.count_nonzero((red > 210) & (green > 150) & (blue < 160)) > 1100
            and np.count_nonzero(red[16:42, 16:42] < 85) > 125)


def _claim(frame, mode, ledger):
    _verify_uid(frame, ledger)
    page = _page(frame, mode)
    if not page or page in ("主页", "模拟宇宙", "章节条件", "奖励一览", "行者之道·远行", "行者之道", "觐见行迹"):
        return frame
    for _ in range(20):
        if page in ROW_REWARDS:
            row, button = _row_button(frame, page)
        elif page == "节点详情":
            if trail_detail(frame)[0] not in TRAIL_REWARDS:
                return frame
            button = frame.find("领取", "领取奖励", area=(1300, 460, 1880, 1010))
            if not button and _extra_gift(frame):
                current = observe()
                _verify_uid(current, ledger)
                if (_page(current, mode) != page or trail_detail(current) != trail_detail(frame)
                        or not _extra_gift(current)):
                    raise Intervention("行者之道节点或额外奖励已变化，已停止领取。")
                if not click(1824, 984):
                    raise Intervention("未能点击行者之道额外奖励，请核实礼盒状态。")
                return _arrive(mode, ledger, {page, "行者之道"}, node_reward=trail_detail(current)[0])
        else:
            button = frame.find("一键领取", "全部领取", "领取全部", area=(1030, 833, 1900, 1050))
            if not button:
                button = frame.find("领取", area=(1380, 205, 1890, 1030))
        if not button:
            return frame
        # 弹窗和奖励列表都可能被切换。再次截屏确认按钮和位置。
        current = observe()
        _verify_uid(current, ledger)
        x, y = button.point
        if _page(current, mode) != page or not current.has(button.text, area=(x-28, y-20, x+29, y+21)):
            return _arrive(mode, ledger, {page})
        if page in ROW_REWARDS:
            fresh_row, fresh = _row_button(current, page)
            if fresh_row != row or not fresh or abs(fresh.point[0]-x) > 28 or abs(fresh.point[1]-y) > 20:
                return _arrive(mode, ledger, {page})
        if page == "节点详情" and trail_detail(current)[0] != trail_detail(frame)[0]:
            raise Intervention("行者之道当前选中的节点发生变化，已停止领取。")
        click(x, y)
        sleep(.65)
        previous = frame
        frame = _arrive(mode, ledger, {page, "行者之道"} if page == "节点详情" else {page})
        if page == "节点详情" and _page(frame, mode) != page:
            return frame
        if frame.has(button.text, area=(x-28, y-20, x+29, y+21)):
            if _rows(previous) == _rows(frame):
                return frame
    return frame


def _rows(frame):
    return tuple(label.text for label in frame.texts((455, 201, 1860, 1000)))


def _inspect_locks(frame, ledger, attempted):
    """仅点名称和锁都能复核的菱形。没有读到详情时仍可使用内置的章节表。"""
    while _page(frame, SWARM) == "章节":
        _verify_uid(frame, ledger)
        pending = [(name, xy) for name, xy in chapters.visible_locks(frame).items()
                   if name not in attempted and name not in ledger.data["chapter_requirements"]
                   and ledger.data["chapters"].get(name) != 0]
        if not pending:
            break
        name, (x, y) = pending[0]
        attempted.add(name)
        current = observe()
        _verify_uid(current, ledger)
        if _page(current, SWARM) != "章节":
            raise Intervention("章节星图发生变化，已停止查看解锁条件。")
        point = chapters.visible_locks(current).get(name)
        if not point or abs(point[0]-x) > 14 or abs(point[1]-y) > 14:
            frame = current
            continue
        click(*point)
        sleep(.45)
        frame = _arrive(SWARM, ledger, {"章节", "章节条件"})
        if _page(frame, SWARM) == "章节条件":
            condition = chapters.requirement(frame, name)
            if condition and condition != chapters.REQUIREMENTS[name]:
                # 新版本有变化时以两帧一致的游戏文案为准，避免误读数字污染后续排程。
                frame = _arrive(SWARM, ledger, {"章节条件"})
                if chapters.requirement(frame, name) != condition:
                    condition = None
            if condition and ledger.record_requirement(frame, name):
                log.info(f"确认章节「{name}」需要{condition[0]}点，通关第{'一二三'[condition[1]-1]}位面。")
            click(*chapters.detail_close(frame).point)
            frame = _arrive(SWARM, ledger, {"章节"})
    return frame


def _chapter_link(frame, attempted):
    for name, y in chapter_rows(frame):
        if name in chapters.REQUIREMENTS and name not in attempted and 353 <= y <= 798:
            if button := frame.find("前往", area=(1310, y-24, 1495, y+24)):
                return name, button.point
    return None


def _chapters(frame, ledger):
    """星图上的锁和列表中的「前往」各最多尝试一次。列表跳转后从头读取新位置。"""
    attempted = set(ledger.data["chapter_requirements"])
    jumped = set()
    for _ in range(len(chapters.REQUIREMENTS) + 1):
        if _page(frame, SWARM) == "章节":
            frame = _inspect_locks(frame, ledger, attempted)
            click(1790, 939)
            frame = _arrive(SWARM, ledger, {"章节收集奖励", "章节"})
        if _page(frame, SWARM) != "章节收集奖励":
            break

        excluded = attempted | jumped
        frame = _list(frame, SWARM, ledger, stop=lambda f: _chapter_link(f, excluded))
        link = _chapter_link(frame, excluded)
        if not link:
            break
        name, (x, y) = link
        current = observe()
        _verify_uid(current, ledger)
        if _page(current, SWARM) != "章节收集奖励":
            raise Intervention("章节收集奖励页面发生变化，已停止定位章节。")
        # 滚动停止前，两次读到的同一行常相差几像素。只点击复核帧上的按钮。
        fresh = _chapter_link(current, excluded)
        if (not fresh or fresh[0] != name or abs(fresh[1][0] - x) > 12 or abs(fresh[1][1] - y) > 12):
            frame = current
            continue
        jumped.add(name)
        click(*fresh[1])
        sleep(1)
        frame = _arrive(SWARM, ledger, {"章节收集奖励", "章节"})
    return frame


def _list(frame, mode, ledger, scroll=True, *, stop=None):
    page = _page(frame, mode)
    frame = _claim(frame, mode, ledger)
    if scroll and not frame.has("未解锁", area=(1640, 225, 1910, 1020)):
        for _ in range({"章节收集奖励": 5, "秘闻奖励": 14}.get(page, 3)):
            if stop and stop(frame):
                break
            before = _rows(frame)
            if page == "章节收集奖励":
                drag(907, 749, 907, 419)
            elif page == "难题" and ledger._jade_claimed("初级难题"):
                break
            elif page == "秘闻奖励":
                # 跳过材料后，后续星琼档可能仍在下方。每次滚两行，遇到未解锁档即停。
                if ledger._claimed("秘闻") or frame.has("进行中", area=(1310, 350, 1495, 800)):
                    break
                drag(1190, 733, 1190, 453)
            else:
                drag(1160, 869, 1160, 316)
            sleep(.65)
            frame = _arrive(mode, ledger, {page})
            frame = _claim(frame, mode, ledger)
            if before == _rows(frame):
                break
    return frame


def _selectable_node(frame, x, y, state):
    return (state in ("进行中", "待领取", "可领取", "领取奖励")
            or state == "已完成" and _notified(frame, x+50, y-40))


def _trail(frame, ledger):
    """以名称和状态定位可见节点。图标在名称上方约 130 像素，点击后重新读右侧详情。"""
    visited = set()
    for _ in range(12):
        if _page(frame, SWARM) != "行者之道":
            break
        available = [(state == "进行中", name, x, y)
                     for name, (x, y), state in trail_nodes(frame)
                     if name in TRAIL_REWARDS and _selectable_node(frame, x, y, state)
                     and name not in visited and y >= 298]
        if not available:
            # 上方仍有进行中的分支时，下方也可能已有新节点。不要在第一处「进行中」停止。
            if visited and not any(y >= 700 for _, (_, y), _ in trail_nodes(frame)):
                break
            # 后续节点位于当前视野下方。只在仍处于已核实的任务树时滚动。
            before = _rows(frame)
            drag(1021, 829, 1021, 373)
            frame = _arrive(SWARM, ledger, {"行者之道"})
            if before == _rows(frame):
                break
            continue
        _, name, x, y = min(available)
        current = observe()
        _verify_uid(current, ledger)
        if _page(current, SWARM) != "行者之道":
            return _arrive(SWARM, ledger, {"行者之道"})
        if not any(n == name and abs(px - x) <= 18 and abs(py - y) <= 18 and _selectable_node(current, px, py, s)
                   for n, (px, py), s in trail_nodes(current)):
            # 行者之道首次打开时整棵树会上移约 30 像素。下一轮取新位置并再次复核。
            frame = current
            continue
        visited.add(name)
        # 顶行的图标有时被「点亮行者之道」提示条盖住，此时点同一根柱子的下半段。
        click(x, y - (60 if y < 390 else 130))
        frame = _arrive(SWARM, ledger, {"行者之道", "节点详情"})
        if detail := trail_detail(frame):
            if detail[0] != name:
                raise Intervention("选中的行者之道与目标名称不符，请核对当前节点。")
            frame = _claim(frame, SWARM, ledger)
            if _page(frame, SWARM) == "节点详情":
                key("esc")
                frame = _arrive(SWARM, ledger, {"行者之道", "觐见行迹", "主页"})
    return frame


def _open_gold_rewards(frame, ledger):
    """转场开始时可能仍截到主页。两次核实仍在主页后才允许再点一次。"""
    expected = {"主页", "测试", "难题"}
    for attempt in range(2):
        _verify_uid(frame, ledger)
        if _page(frame, GOLD) != "主页":
            raise Intervention("未能确认黄金与机械主页，已停止操作。")
        if frame.has("未解锁", "尚未解锁", area=(15, 845, 425, 1050), contains=True):
            log.info("黄金与机械的玩法奖励尚未解锁，本次继续探索。")
            return frame
        button = frame.find("玩法奖励", area=(30, 900, 370, 1040))
        if button:
            click(*button.point)
        elif attempt:
            break
        for _ in range(2 if button else 1):
            frame = _arrive(GOLD, ledger, expected)
            if _page(frame, GOLD) != "主页":
                return frame
    log.warning("未能从黄金与机械主页进入玩法奖励，本次跳过该页，保留已有进度。")
    return frame


def _gold(frame, ledger):
    for tab, categories in (("测试", GROUPS), ("难题", ("初级难题",))):
        if _page(frame, GOLD) != tab:
            title = frame.find(tab, area=TAB)
            if not title:
                raise Intervention("没有识别到黄金与机械的奖励标签，已停止点击。")
            click(*title.point)
            frame = _arrive(GOLD, ledger, {tab})
        for category in categories:
            button = next((l for l in frame.texts(SIDE) if _clean(l.text).startswith(category)), None)
            if button:
                click(*button.point)
                frame = _arrive(GOLD, ledger, {tab})
                frame = _list(frame, GOLD, ledger, scroll=category not in GROUPS)
    return frame


def _return(frame, mode, ledger):
    for _ in range(3):
        _verify_uid(frame, ledger)
        if is_home(frame, mode):
            return frame
        page = _page(frame, mode)
        if not page:
            break
        if page == "章节条件":
            click(*chapters.detail_close(frame).point)
        else:
            key("esc")
        frame = _arrive(mode, ledger, ())
    raise Intervention(f"未能从奖励页返回「{mode}」主页，请手动返回再继续。")


def audit_catalog(frame, ledger):
    """总图鉴由模拟宇宙共享，只从明确的入口、栏目或奖励按钮操作。"""
    mode = ledger.mode
    page = _page(frame, mode)
    if page not in (*CATALOGS, "主页", "模拟宇宙"):
        return frame
    _verify_uid(frame, ledger)
    home = page if page in ("主页", "模拟宇宙") else None
    if home:
        button = frame.find("图鉴", "模拟宇宙图鉴", area=(32, 145, 1880, 1040))
        if not button:
            return frame
        click(*button.point)
        frame = _arrive(mode, ledger, CATALOGS)
    else:
        ledger.observe(frame)
    frame = _claim(frame, mode, ledger)
    for kind in INDEX:
        if _page(frame, mode) != "图鉴":
            break
        button = frame.find(kind, kind[:2], area=(32, 135, 1880, 910))
        if not button:
            continue
        click(*button.point)
        frame = _arrive(mode, ledger, {"图鉴", kind})
        frame = _claim(frame, mode, ledger)
        if _page(frame, mode) == kind:
            key("esc")
            frame = _arrive(mode, ledger, {"图鉴", "主页", "模拟宇宙"})
    for _ in range(2):
        if _page(frame, mode) not in CATALOGS:
            break
        key("esc")
        frame = _arrive(mode, ledger, {"图鉴", "主页", "模拟宇宙"})
    if _page(frame, mode) not in ({home} if home else {"主页", "模拟宇宙"}):
        raise Intervention("已停止核对图鉴，请回到模拟宇宙或当前扩展玩法的主页后继续。")
    return frame


def audit(frame, mode, ledger):
    """从玩法主页或识别出的奖励子页面开始，核对后回到同一玩法主页。"""
    _verify_uid(frame, ledger)
    if mode != ledger.mode or not _page(frame, mode) or _page(frame, mode) == "模拟宇宙":
        raise Intervention(f"没有识别到「{mode}」主页或奖励页面，无法核对领取状态。")
    ledger.observe(frame)
    frame = _return(_claim(frame, mode, ledger), mode, ledger)
    if mode == GOLD:
        with ledger.collect_test_groups():
            frame = _open_gold_rewards(frame, ledger)
            if _page(frame, GOLD) in ("测试", "难题"):
                frame = _return(_gold(frame, ledger), mode, ledger)
        links = (("骰面图鉴", (335, 180, 870, 380)), ("解锁进度", (1150, 510, 1630, 735)))
    else:
        links = (("行者之道", (150, 120, 1780, 780)), ("觐见行迹", (150, 120, 1780, 780)),
                  ("寰宇蝗灾章节", (180, 130, 1750, 780)), ("解锁进度", (1150, 510, 1630, 735)))
    for name, area in links:
        button = frame.find(name, area=area)
        if name == "觐见行迹" and not button:
            button = frame.find("勤见行迹", area=area)
        if not button:
            continue
        click(*button.point)
        sleep(.65)
        frame = _arrive(mode, ledger, ())
        if is_home(frame, mode):
            continue
        if mode == SWARM and _page(frame, mode) == "章节":
            frame = _chapters(frame, ledger)
        elif _page(frame, mode) == "秘闻" and frame.has("解锁进度", area=(1440, 855, 1870, 1008), contains=True):
            click(1790, 939)
            frame = _arrive(mode, ledger, ())
            if _page(frame, mode) == "秘闻奖励":
                frame = _list(frame, mode, ledger)
        elif mode == SWARM and _page(frame, mode) in ("觐见行迹", "行者之道"):
            trail = frame.find("行者之道", area=(45, 130, 1880, 1040))
            if trail and _page(frame, mode) == "觐见行迹":
                click(*trail.point)
                frame = _arrive(SWARM, ledger, {"行者之道"})
            frame = _trail(frame, ledger)
        else:
            frame = _claim(frame, mode, ledger)
        frame = _return(frame, mode, ledger)
    return audit_catalog(frame, ledger)
