"""寰宇蝗灾的复活装置。仅从已核实的场景交互进入，不使用下载装置。"""
import re

from module.logger import log
from . import shop
from .actions import Intervention, click, key, observe, sleep


_PRICE = (1230, 945, 1340, 1020)
_RESET = (1350, 935, 1885, 1035)
_COST = 80


def fallen_slots(frame):
    """返回阵亡队员的序号。无法看清四个槽位时返回 None，防止把过场或残血当成阵亡。"""
    if not frame.ocr_read or not frame.has("状态效果", area=(1610, 150, 1910, 315), contains=True):
        return None
    fallen = []
    for slot, y in enumerate((340, 434, 527, 621), 1):
        # 即使只剩一丝红血，血条的整行黑边仍在。阵亡时黑边和填充一起消失。
        edge = (frame.crop((1665, y-2, 1771, y-1)).max(axis=2) < 15).mean()
        r, g, b = frame.crop((1667, y-1, 1685, y+2)).transpose(2, 0, 1)
        color = ((g > 220) & (b > 220) & (r < 220)) | ((r > 185) & (g < 90) & (b < 60))
        portrait = frame.crop((1789, y-55, 1825, y-11)).max(axis=2)
        bright = (portrait > 145).mean()
        if edge > .75 and color.any() and bright > .2:
            continue
        if (edge > .35 or color.any() or bright > .08 or portrait.std() < 10
                or not any(re.search(r"[一-龥]", row.text) for row in frame.texts((1580, y-43, 1798, y-5)))):
            return None
        fallen.append(slot)
    return tuple(fallen) if len(fallen) < 4 else None


def _panel(frame):
    return (frame.ocr_read and frame.has("角色重置", area=(30, 35, 460, 125))
            and frame.has("角色重置", area=(1180, 85, 1870, 180))
            and not frame.has("状态效果", area=(1610, 150, 1910, 315), contains=True)
            and not frame.has("取消", "确认", "确定", "是否", "购买", "星琼", "开拓力", "燃料",
                              "古老梦华", "沉浸器", "下载角色", "放弃", "结算", contains=True))


def _cards(frame):
    # 重置页只列出不能战斗的角色。通过卡片底部的等级定位，避免点到空位或其他栏目。
    return sorted((row.point, row.text) for row in frame.texts((1200, 400, 1860, 540))
                  if re.fullmatch(r"等级[1-9]\d?", row.text))


def _offer(frame, count):
    if (not _panel(frame) or not frame.has("宇宙碎片", area=(1180, 180, 1900, 325), contains=True)
            or not frame.has("选择无法战斗的角色", area=(1180, 275, 1900, 390), contains=True)):
        return None
    button = frame.find("重置", area=_RESET)
    cards = _cards(frame)
    if not button or len(cards) != count:
        return None
    balance = shop.number(frame, shop.BALANCE)
    price = shop.number(frame, _PRICE)
    if balance is None or balance < _COST or price not in (0, _COST):
        return None
    return balance, price, cards, button


def _select(frame, count, refresh):
    offer = _offer(frame, count)
    if not offer:
        return frame, None
    balance, price, cards, _ = offer
    if price == 0:
        (x, y), _ = cards[0]
        if not click(x, y-55):
            return frame, None
        frame = refresh()
    elif count > 1:
        # 多人时若进入页面就已有选中项，无法核实选中了几人。
        return frame, None
    # 选中后连续两帧核对费用、余额和卡片。只有一名候选时也允许装置自动选中。
    for attempt in range(2):
        if attempt:
            frame = refresh()
        selected = _offer(frame, count)
        if (not selected or selected[:2] != (balance, _COST)
                or any(a[1] != b[1] or abs(a[0][0]-b[0][0]) > 10 for a, b in zip(cards, selected[2]))):
            return frame, None
    return frame, (balance, selected[3])


def use(frame, slots, guard):
    """每次只复活一人。扣款与卡片减少都得到核实后，才允许处理下一人。"""
    def refresh():
        sleep(.75)
        current = observe()
        guard(current)
        return current

    guard(frame)
    for _ in range(3):
        if _panel(frame):
            break
        frame = refresh()
    for count in range(len(slots), 0, -1):
        if not _panel(frame):
            break
        frame, selected = _select(frame, count, refresh)
        if not selected:
            log.warning("无法核实阵亡角色、复活费用或碎片不足，跳过复活。")
            break
        balance, button = selected
        log.info(f"尝试复活一名队员，本局碎片 {balance}，费用 {_COST}。")
        if not click(*button.point):
            raise Intervention("复活操作未能发出，已停止支付。")
        for _ in range(5):
            frame = refresh()
            if fallen_slots(frame) is not None:
                break
            if (_panel(frame) and shop.number(frame, shop.BALANCE) == balance - _COST
                    and len(_cards(frame)) == count - 1):
                break
        else:
            log.warning("未核实复活扣款结果，不再重复支付。")
            break
    if _panel(frame):
        if not key("esc"):
            raise Intervention("未能退出复活装置，请手动返回当前区域。")
        frame = refresh()
    for _ in range(3):
        after = fallen_slots(frame)
        if after is not None:
            restored = sorted(set(slots) - set(after))
            if restored:
                log.info(f"已在队伍栏核实第 {'、'.join(map(str, restored))} 位角色恢复战斗能力。")
            else:
                log.warning("未确认角色恢复战斗能力，本区域不再尝试复活。")
            return frame
        frame = refresh()
    raise Intervention("无法核实复活装置操作后的队伍状态，已停止重复操作。")
