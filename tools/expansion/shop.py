"""只在寰宇蝗灾的祝福商店及休息区使用当局宇宙碎片。"""
from module.logger import log
from tasks.weekly.unknowable_workbench import number
from .actions import Intervention, click, key, observe, sleep
from .goals import SWARM

BALANCE = (1685, 34, 1800, 95)
PRICE = (1490, 950, 1585, 1018)
BUY = (1610, 930, 1870, 1030)
SLOTS = (170, 386, 602, 818, 1034, 1250)
ENHANCE = ("湮灭回归不等式", "帝弓断空彻太清", "寰宇热寂特征数", "反物质非逆方程", "星间构筑·亚共晶体",
           "神性构筑·超静定场", "明澈琉璃身", "宝光烛日月", "云镝逐步离", "桑弧蓬矢")
REST_BALANCE = (1700, 34, 1830, 95)
REST_OPTIONS = (("购买1个奇物", 120), ("购买1个1星祝福", 80), ("强化2个随机祝福", 180))


def can_spend(target):
    return "保留宇宙碎片" not in target and "已毁的信用点帝国" not in target


def enabled(level, target):
    return level in (4, 5) and can_spend(target)


def rest_menu(frame):
    return (frame.has(SWARM, area=(20, 12, 440, 76))
            and frame.has("事件", area=(20, 55, 400, 122))
            and frame.has("休息区", area=(120, 860, 460, 985))
            and frame.has("查看已有祝福", area=(1400, 15, 1695, 140))
            and frame.has("离开这里。", area=(1310, 410, 1840, 1010))
            and not frame.has("星琼", "开拓力", "古老梦华", "沉浸器", "确认购买", "取消", contains=True))


def rest_step(frame, goal):
    """黑塔的商品和价格分两行。确认按钮必须在所选卡片内，支付后等待独立结果。"""
    if not rest_menu(frame):
        return False
    goal["shop_visited"] = True
    budget = number(frame, REST_BALANCE)
    confirm = frame.find("确认", "确定", area=(1320, 145, 1850, 1010))
    if "rest_expected" in goal:
        if budget != goal["rest_expected"] or confirm:
            return False
        log.info(f"休息区交易已扣款，余额 {budget} 宇宙碎片。")
        goal.pop("rest_expected")
    rows = frame.texts((1320, 145, 1850, 1010))
    for name, cost in REST_OPTIONS:
        if budget is None or budget < cost or name in goal.get("rest_paid", ()):
            continue
        label = next((r for r in rows if r.text.lstrip("米＊*").rstrip("。") == name), None)
        if not label:
            continue
        y = label.point[1]
        if not frame.has(f"消耗{cost}宇宙碎片。", area=(1320, y+22, 1700, y+75)):
            continue
        if confirm:
            if goal.get("rest_selected") != (name, budget) or not y <= confirm.point[1] <= y+130:
                return False
            log.info(f"休息区{name}，本局碎片 {budget}，费用 {cost}。")
            if not click(*confirm.point):
                raise Intervention("休息区购买未发出，已停止支付。")
            goal.setdefault("rest_paid", []).append(name)
            goal.pop("rest_selected")
            goal["rest_expected"] = budget - cost
            return True
        if click(*label.point):
            goal["rest_selected"] = name, budget
            return True
        return False
    if confirm:
        return False
    leave = frame.find("离开这里。", area=(1310, 410, 1840, 1010))
    return bool(leave) and click(*leave.point)


def catalog(frame):
    return (frame.has(SWARM, area=(20, 12, 440, 76))
            and frame.has("祝福商店", area=(20, 52, 480, 122))
            and frame.has("商品列表", area=(40, 145, 460, 220), contains=True)
            and frame.has("批量选择", area=(1220, 150, 1425, 220))
            and not frame.has("星琼", "开拓力", "古老梦华", "沉浸器", "确认购买", "取消", contains=True))


def enhancement(frame):
    return (frame.has(SWARM, area=(20, 12, 440, 76))
            and frame.has("祝福强化", area=(20, 52, 480, 122))
            and frame.has("所有祝福", area=(30, 120, 440, 220), contains=True)
            and not frame.has("星琼", "开拓力", "古老梦华", "沉浸器", "购买", "取消", contains=True))


def _upgrade_slot(frame, name):
    for x in SLOTS:
        for y in (398, 690):
            labels = frame.texts((x-96, y-28, x+96, y+28))
            price_box = (x-58, y+45, x+82, y+108)
            if len(labels) != 1 or frame.has("已强化", area=price_box):
                continue
            prefix = labels[0].text.rstrip("….")
            if len(prefix) >= 4 and (name.startswith(prefix) or name.endswith(prefix)):
                return x, y, price_box
    return None


def enhance(frame, guard):
    """首领前的黑塔强化界面。只支付已选中、名称和两处价格均能核实的常用祝福。"""
    for name in ENHANCE:
        guard(frame)
        if not enhancement(frame):
            raise Intervention("未确认祝福强化页，已停止强化。")
        budget = number(frame, BALANCE)
        if budget is None or budget < 100:
            break
        slot = _upgrade_slot(frame, name)
        if not slot:
            continue
        x, y, box = slot
        price = number(frame, box)
        if price not in (100, 130, 160) or price > budget or not click(x, y):
            continue
        sleep(.75)
        frame = observe()
        guard(frame)
        button = frame.find("强化", area=BUY)
        if (not enhancement(frame) or not button or not frame.has(name, area=(1420, 100, 1890, 182))
                or not frame.has("强化后效果", area=(1420, 410, 1880, 740))
                or number(frame, BALANCE) != budget or number(frame, box) != price or number(frame, PRICE) != price):
            continue
        log.info(f"强化「{name}」，本局碎片 {budget}，费用 {price}。")
        if not click(*button.point):
            raise Intervention("强化操作未能发出，已停止支付。")
        for _ in range(6):
            sleep(.9)
            frame = observe()
            guard(frame)
            if (frame.has("获得祝福", area=(670, 130, 1260, 235))
                    and frame.has("已强化", area=(700, 245, 1100, 370))
                    and (close := frame.find("点击空白处关闭", area=(650, 800, 1260, 990)))):
                click(*close.point)
                continue
            if (enhancement(frame) and number(frame, BALANCE) == budget-price
                    and frame.has("已强化", area=(x-96, y+45, x+96, y+108))):
                log.info(f"已强化「{name}」，剩余 {budget-price} 宇宙碎片。")
                break
        else:
            raise Intervention("未核实强化结果，停止重复支付。")
    if not enhancement(frame):
        raise Intervention("未能核实强化界面。")
    key("esc")
    sleep(1.2)
    return observe()


def _selection(frame, x):
    names = frame.texts((1420, 104, 1890, 182))
    labels = frame.texts((x-96, 368, x+96, 428))
    if len(names) != 1 or not labels:
        return None
    name = names[0].text
    if not any(name.startswith(s.text.rstrip("….")) and len(s.text.rstrip("….")) >= 2 for s in labels):
        return None
    price = number(frame, (x-58, 443, x+82, 506))
    charged = number(frame, PRICE)
    if price not in (100, 200, 300) or charged != price:
        return None
    info = "".join(s.text for s in frame.texts((1420, 345, 1900, 720)))
    return name, price, info


def survey(frame, budget, guard):
    if budget is None or budget < 100 or not _single(frame):
        return []
    offers = []
    for x in SLOTS:
        if not catalog(frame) or number(frame, BALANCE) != budget:
            raise Intervention("祝福商店页面或碎片余额变化，未继续选购。")
        if not click(x, 318):
            continue
        sleep(.55)
        frame = observe()
        guard(frame)
        if not catalog(frame) or not _single(frame) or number(frame, BALANCE) != budget:
            raise Intervention("未返回祝福商店，已暂停选购。")
        current = _selection(frame, x)
        if current:
            name, price, info = current
            if price <= budget:
                offers.append((x, name, price, info))
    return offers


def _value(offer):
    _, name, _, effect = offer
    if not effect:
        return 0
    if any(t in effect for t in ("抵抗致命", "受到的伤害降低", "受到伤害降低", "分摊")):
        return 10
    if any(t in effect for t in ("造成的伤害提高", "全体造成", "暴击伤害提高", "暴击率提高")):
        return 9
    if "提供护盾时" in effect and "获得" in effect:
        return 8
    if "解除" in effect and "负面效果" in effect:
        return 7
    if "反震" in effect and "伤害" in effect:
        return 6
    if "护盾" in effect or "伤害提高" in effect or "攻击力提高" in effect:
        return 5
    if "回复" in effect and "生命值" in effect:
        return 4
    return 0


def buy(frame, guard):
    # 商店标题先出现，余额和单选开关可能还在入场动画中。只等待读取，不切换购买模式。
    for attempt in range(3):
        guard(frame)
        if not catalog(frame):
            raise Intervention("未确认祝福商店，停止选购。")
        budget = number(frame, BALANCE)
        if budget is not None and _single(frame):
            break
        if attempt < 2:
            sleep(.6)
            frame = observe()
    offers = survey(frame, budget, guard)
    if budget is None or not _single(frame):
        log.warning("未能核实宇宙碎片余额或商店单选模式，跳过本次购买。")
    elif budget < 100:
        log.info(f"剩余 {budget} 宇宙碎片，不足以购买祝福。")
    elif not any(map(_value, offers)):
        log.info(f"本局碎片 {budget}，未找到价格和效果均符合条件的祝福，留待休整区使用。")
    for offer in sorted(offers, key=_value, reverse=True):
        x, name, price, _ = offer
        if not _value(offer) or price > budget:
            continue
        frame = observe()
        guard(frame)
        if not catalog(frame) or not _single(frame) or number(frame, BALANCE) != budget:
            raise Intervention("商店状态变化，停止选购。")
        if not click(x, 318):
            continue
        sleep(.7)
        frame = observe()
        guard(frame)
        # 复用不可知域的金额补读和单次支付规则。只允许单选模式，不对未核实的弹窗确认。
        button = frame.find("购买", area=BUY)
        if (not catalog(frame) or not button or number(frame, BALANCE) != budget
                or not _single(frame) or (_selection(frame, x) or ())[:2] != (name, price)):
            log.warning(f"单选、祝福或标价未能复核，已跳过「{name}」。")
            continue
        log.info(f"选购「{name}」，本局碎片 {budget}，费用 {price}。")
        if not click(*button.point):
            raise Intervention("商店购买操作未能发出，已停止选购。")
        for _ in range(6):
            sleep(.75)
            frame = observe()
            guard(frame)
            if frame.has("获得祝福", area=(650, 90, 1260, 255)):
                close = frame.find("点击空白处关闭", area=(570, 720, 1350, 1050))
                if close:
                    click(*close.point)
                    continue
            if (catalog(frame) and number(frame, BALANCE) == budget - price
                    and frame.has("已售罄", area=(x-96, 438, x+96, 508))):
                budget -= price
                log.info(f"购得「{name}」，剩余 {budget} 宇宙碎片。")
                break
        else:
            raise Intervention("未确认祝福购买结果，已停止重复支付。")
        if budget < 100:
            break
    frame = observe()
    guard(frame)
    if not catalog(frame):
        raise Intervention("离店前未确认商店页面。")
    key("esc")
    sleep(1.2)
    return observe()


def _single(frame):
    # 单选模式的白色圆点位于开关左侧。
    return ((frame.crop((1208, 182, 1224, 197)).min(axis=2) > 210).sum() > 100
            and (frame.crop((1244, 182, 1260, 197)).min(axis=2) > 210).sum() < 50)
