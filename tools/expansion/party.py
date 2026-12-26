"""在下载初始角色页，按本账号已核对的角色头像补齐队伍。"""
import cv2
import numpy as np
from PIL import Image

from .actions import Intervention, click, drag, observe, sleep

SLOTS = (669, 775, 880, 986)
ROSTER = (50, 105, 510, 920)


def download_page(frame, mode):
    title = (30, 12, 460, 124)
    return (frame.has(mode, area=title) and frame.has("下载初始角色", area=title)
            and frame.has("下载角色", area=(535, 695, 900, 800))
            and frame.has("启动「模拟宇宙」", area=(1050, 835, 1910, 1060)))


def occupied(frame, x):
    area = (x-30, 804, x+30, 864)
    if frame.match("./assets/images/share/universe/empty_character_slot.png", area, .8):
        return False
    pixels = frame.crop(area)
    return np.count_nonzero((np.ptp(pixels, axis=2) > 12) & (pixels.max(axis=2) > 55)) >= 200


def _portrait(ledger, name, kind, size):
    try:
        file = ledger.file.with_name(f"{kind}-{name}.png")
        with Image.open(file) as image:
            if image.size != (size, size):
                raise ValueError()
            pixels = np.asarray(image.convert("RGB"))
            if pixels.std(axis=(0, 1)).max() < 12:
                raise ValueError()
            return pixels
    except (OSError, ValueError) as exc:
        raise Intervention(f"已指定队伍，缺少「{name}」的有效本机头像。请核对四人并手动启动后接续。") from exc


def _match(pixels, sample):
    return cv2.matchTemplate(pixels, sample, cv2.TM_CCOEFF_NORMED)


def _prefix(frame, ledger, portraits):
    if not ledger.account_matches(frame) or not download_page(frame, ledger.mode) or frame.has(
            "确认", "取消", "消耗", "覆盖", "放弃", area=(300, 220, 1640, 865), contains=True):
        raise Intervention("无法确认当前账号及下载角色页面，已停止配队。")
    count = 0
    for i, x in enumerate(SLOTS):
        if not occupied(frame, x):
            continue
        if i != count or _match(frame.crop((x-32, 802, x+32, 866)), portraits[i]).max() < .92:
            raise Intervention(f"第 {i+1} 个位置未核对为「{ledger.party[i]}」，请检查队伍顺序。")
        count += 1
    return count


def _locate(frame, sample):
    scores = _match(frame.crop(ROSTER), sample)
    _, score, _, (x, y) = cv2.minMaxLoc(scores)
    if score < .92:
        return None
    scores[max(0, y-30):y+31, max(0, x-30):x+31] = 0
    if scores.max() >= .90:
        raise Intervention("名册中出现多个相似头像，已停止配队。")
    return ROSTER[0] + x + 45, ROSTER[1] + y + 45


def prepare(frame, ledger):
    """只补空槽。每次点击后验证完整前缀，页面未更新时不重复点选。"""
    portraits = [_portrait(ledger, n, "team", 58) for n in ledger.party]
    count = _prefix(frame, ledger, portraits)
    for i in range(count, len(SLOTS)):
        sample = _portrait(ledger, ledger.party[i], "roster", 90)
        # 恢复时名册可能停在中段，先向前翻至开头，再向后查找。
        backwards = True
        for attempt in range(21):
            point = _locate(frame, sample)
            if point:
                break
            if attempt == 20:
                break
            if attempt >= 10:
                backwards = False
            start, end = (280, 829) if backwards else (829, 280)
            if not drag(286, start, 286, end):
                raise Intervention("未能滚动角色名册，已停止配队。")
            sleep(1.2)
            current = observe()
            if _prefix(current, ledger, portraits) != i:
                raise Intervention("翻页时队伍发生变化，已停止配队。")
            still = np.mean(cv2.absdiff(frame.crop(ROSTER), current.crop(ROSTER))) < 2
            frame = current
            if still:
                if not backwards:
                    break
                backwards = False
        if not point:
            raise Intervention(f"名册中未找到「{ledger.party[i]}」，请检查角色筛选条件。")
        if not click(*point):
            raise Intervention(f"未能点选「{ledger.party[i]}」，已保留下载页面。")
        sleep(.8)
        frame = observe()
        if _prefix(frame, ledger, portraits) != i+1:
            raise Intervention(f"未能确认选中「{ledger.party[i]}」，已保留下载页面。")
    return frame
