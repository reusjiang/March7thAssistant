"""模拟宇宙扩展玩法的跨局计划。计划中的胜场和奖励页的凭据分别记录。"""

import json
import re
import time
import unicodedata
from contextlib import contextmanager
from pathlib import Path

import cv2
import numpy as np

from utils.data_files import atomic_json
from . import chapters
from .chapters import CHAPTERS


GOLD = "黄金与机械"
SWARM = "寰宇蝗灾"
PATHS = ("毁灭", "巡猎", "存护", "记忆", "虚无", "丰饶", "欢愉")
SWARM_PATHS = (*PATHS, "繁育")
GOLD_PATHS = (*SWARM_PATHS, "智识")
# 四组自定义骰的测试分别要求难度Ⅰ至Ⅳ。装配页与排程使用同一张表。
DICE_GROUPS = (("扑满推演", "行者共生", "超距信标"), ("事件推演", "战斗推演", "追猎"),
               ("倒计时", "琥珀障壁", "投资出售"), ("公司时刻", "奇物推演", "数据膨胀"))
TEST_LEVELS = {die: level for level, group in enumerate(DICE_GROUPS, 1) for die in group}
DICE = tuple(TEST_LEVELS)
INDEX = ("祝福图鉴", "奇物图鉴", "事件图鉴")
# 保留完整的游戏栏目供 OCR 和旧账本使用。只有含星琼的目标参与排程与完成判断。
SECTIONS = {
    GOLD: ("首通", "秘闻", "测试", "命途测试", "初级难题", "进阶难题", "骰面图鉴", *INDEX),
    SWARM: ("首通", "章节", "行者之道", "远行", *INDEX),
}
JADE_SECTIONS = {
    GOLD: ("首通", "秘闻", "测试", "初级难题", "骰面图鉴", *INDEX),
    SWARM: ("首通", "章节", "行者之道", *INDEX),
}
JADE_CHALLENGE = 6
JADE_SECRETS = (1, 5, 9, 13, 17, 21, 25)
TOTALS = {"首通": {5}, "秘闻": {28}, "章节": {13, 14}, "测试": {12}, "命途测试": {9},
          "初级难题": {12}, "进阶难题": {13}, "行者之道": {24, 31}, "远行": {10}}
GROUPS = ("信标", "区域", "知识", "异质")
# 节点名称 → 最低目标难度、推荐命途、供选路和事件处理读取的目标。
TRAIL_PLANS = {
    "克里珀信仰虚构危机": (1, "存护", "累计获得宇宙碎片"),
    "生物学大爆炸": (1, "毁灭", "优先强化祝福"),
    "银河最高消费记录": (1, "毁灭", "优先通过战斗区域"),
    "宇宙末日倒计时": (2, "毁灭", "多走战斗区域触发位面紊乱"),
    "交易所的守望者": (2, "记忆", "前往交易区域"),
    "反有机方程研究学潮": (2, "巡猎", "优先带信标的区域"),
    "扑满大量争夺战": (3, "巡猎", "前往扑满区域"),
    "三个启示": (2, "记忆", "前往交易和奖励区域收集奇物"),
    "阿哈失控论启蒙": (3, "欢愉", "触发突发事件"),
    "双重位面转换器": (3, "", "通关第三位面"),
    "化身闪鳞之彩": (3, "", "同局获得2次回响交错，累计2局"),
    "忆泡泄露大灾变": (3, "", "累计获得4个回响构音"),
    "阅读星球的赎罪史": (3, "毁灭", "连续进入3个战斗、战斗·虫群或精英区域，累计4次"),
    "路易斯弗莱明的皮靴": (3, "记忆", "前往交易区域"),
    "快乐二次争夺战": (4, "巡猎", "优先不同类型的扑满区域"),
    "假面文艺复兴": (4, "巡猎", "连续进入不同类型区域"),
    "鲁珀特三世正在路上": (4, "巡猎", "在倒计时为零时进入首领区域"),
    "厨师游侠制药纪": (4, "丰饶", "满生命通过区域"),
    "已毁的信用点帝国": (4, "存护", "保留宇宙碎片到首领区域"),
    "洒满星屑的虫蝶展览": (4, "虚无", "优先空白区域"),
    "混沌灵感的模特": (4, "存护", "累计获得宇宙碎片"),
    "已被透支的未来": (4, "毁灭", "提高扰动等级并通关"),
    "有机情绪大发展时代": (5, "", "轮换三种命途通关难度Ⅴ"),
}
# 只用于在已开放的任务中挑选能补齐缺口的节点。奖励以游戏实际点数为准。
# https://www.hoyolab.com/article/25477443
TRAIL_REWARDS = {
    "克里珀信仰虚构危机": {"存护": 1, "虚无": 2},
    "生物学大爆炸": {"巡猎": 2, "丰饶": 2},
    "银河最高消费记录": {"记忆": 2, "毁灭": 2},
    "宇宙末日倒计时": {"丰饶": 1, "虚无": 3},
    "交易所的守望者": {"存护": 2, "记忆": 1},
    "反有机方程研究学潮": {"毁灭": 2, "欢愉": 2},
    "扑满大量争夺战": {"巡猎": 1, "欢愉": 1},
    "三个启示": {"欢愉": 1, "丰饶": 4},
    "黑网大探险烁金风潮": {"虚无": 1, "巡猎": 3},
    "阿哈失控论启蒙": {"毁灭": 3, "存护": 2},
    "双重位面转换器": {"欢愉": 2, "记忆": 1},
    "化身闪鳞之彩": {"巡猎": 1, "记忆": 4},
    "忆泡泄露大灾变": {"巡猎": 1, "记忆": 2},
    "阅读星球的赎罪史": {"毁灭": 4, "记忆": 4},
    "路易斯弗莱明的皮靴": {"存护": 5, "记忆": 1},
    "快乐二次争夺战": {"巡猎": 2, "欢愉": 2},
    "假面文艺复兴": {"记忆": 1, "欢愉": 4},
    "鲁珀特三世正在路上": {"丰饶": 2, "虚无": 5},
    "厨师游侠制药纪": {"丰饶": 2, "巡猎": 2},
    "已毁的信用点帝国": {"毁灭": 3, "存护": 5},
    "洒满星屑的虫蝶展览": {"虚无": 1, "巡猎": 4},
    "混沌灵感的模特": {"存护": 1, "虚无": 4},
    "已被透支的未来": {"欢愉": 1, "丰饶": 5},
    "有机情绪大发展时代": {"毁灭": 2, "欢愉": 3},
}
ALIASES = {
    "首通": ("首次通关", "首次通关奖励", "首通奖励", "难度奖励"),
    "秘闻": ("秘闻收集", "秘闻解锁", "秘闻奖励"),
    "章节": ("章节收集", "章节奖励", "寰宇蝗灾章节"),
    "行者之道": ("行者之道奖励",),
    "远行": ("行者之道远行",),
    "测试": ("测试奖励", "自定义骰测试"),
    "初级难题": ("初级难题挑战",),
    "进阶难题": ("进阶难题挑战",),
}
LEVELS = {"I": 1, "II": 2, "III": 3, "IV": 4, "V": 5, "一": 1, "二": 2, "三": 3, "四": 4, "五": 5}
LEVEL = re.compile(r"(?:难度(?:等级)?[:：]?|第(?=[一二三四五1-5]难度))([IV]+|[一二三四五1-5])")
COUNT = re.compile(r"(?:解锁|收集|完成|领取)?(?:进度|数量)?[:(]*(\d{1,3})/(\d{1,3})(?!\d)\)?")
CLAIMED = ("已领取", "已领完", "全部已领取", "已全部领取")
UNCLAIMED = ("可领取", "未领取", "待领取", "领取", "领取全部", "一键领取", "全部领取")
ROW_STARTS = tuple({name for sections in SECTIONS.values() for name in sections}
                   | {alias for aliases in ALIASES.values() for alias in aliases}
                   | {kind[:2] for kind in INDEX})


def _clean(text):
    return re.sub(r"[\s「」【】『』·•]", "", unicodedata.normalize("NFKC", text))


def _row(labels, x, y):
    """OCR 可能把名称、数字和按钮拆成多个框。限同一行，遇到下一项标题即停。"""
    parts = []
    for px, py, text in labels:
        if x <= px <= x + 660 and abs(py - y) <= 16:
            if px > x and text.startswith(ROW_STARTS):
                break
            parts.append(text)
    return "".join(parts)


def _counter(title, text):
    """只接纳跟在栏目标题后的完整计数，不拿某一条任务的 1/1 代表整个栏目。"""
    for name in (title, *ALIASES.get(title, ())):
        if text.startswith(name) and (match := COUNT.match(text[len(name):])):
            done, total = map(int, match.groups())
            if done > total or total < 2 or total not in TOTALS.get(title, {total}):
                continue
            suffix = text[len(name) + match.end():]
            if suffix not in ("", "已完成", "已解锁", *CLAIMED, *UNCLAIMED):
                continue
            received = done == total and suffix in CLAIMED
            return [done, total, received]
    return None


def catalog_page(frame, mode):
    """防止将其他玩法图鉴、单张祝福或骰面分类误算作模拟宇宙总图鉴。"""
    title = {_clean(label.text) for label in frame.texts((30, 15, 495, 130))}
    if title.intersection({"差分宇宙", "不可知域", "骰面图鉴", SWARM if mode == GOLD else GOLD}):
        return ""
    if "模拟宇宙图鉴" in title or "模拟宇宙:图鉴" in title:
        return "图鉴"
    if not title.intersection({"模拟宇宙", mode, "模拟宇宙:" + mode}):
        return ""
    return next((kind for kind in (*INDEX, "图鉴") if kind in title), "")


def _level(text):
    match = LEVEL.search(text)
    if not match:
        return 0
    return LEVELS.get(match[1], int(match[1]) if match[1].isdigit() else 0)


def challenge_level(text):
    """初级难题整行匹配，排除同等级的进阶骰子和命途任务。"""
    match = re.fullmatch(r"在折磨难度,?难题等级(?:大于等于|≥)([1-9]|1[0-2])时通关", text)
    return int(match[1]) if match else 0


def secret_rows(frame):
    """秘闻右栏每隔四档有 120 星琼。编号漏读时可按首件奖励定位，但不能推算档位。"""
    numbers = [(int(t), l.point[1]) for l in frame.texts((809, 345, 870, 818))
               if re.fullmatch(r"[1-9]|1\d|2[0-8]", t := _clean(l.text))]
    amounts = [(t, l.point[1] - 28) for l in frame.texts((922, 345, 994, 818))
               if (t := _clean(l.text)).isdigit()]
    for n, y in numbers:
        if n in JADE_SECRETS and all(t == "120" for t, py in amounts if abs(py - y) <= 22):
            yield n, y
    for t, y in amounts:
        if t == "120" and not any(abs(py - y) <= 22 for _, py in numbers):
            yield 0, y


def _checkmark(frame, y, center=1764):
    # 4.8 的已领行右边不是文字，是一个直径 44 的灰色圆圈和向右上角伸出的勾。
    # 用内部两条线段及外圈作比对，避免把同位置的 0/1 或未解锁误当成已领取。
    if not 222 <= y <= 993:
        return False
    gray = cv2.cvtColor(frame.crop((center - 41, y - 34, center + 41, y + 35)), cv2.COLOR_RGB2GRAY)
    pattern = np.zeros((51, 51), np.uint8)
    cv2.circle(pattern, (25, 25), 21, 255, 2)
    cv2.polylines(pattern, [np.int32([(13, 23), (23, 33), (46, 13)])], False, 255, 4)
    score = cv2.matchTemplate(255 - gray, pattern, cv2.TM_CCOEFF_NORMED)
    # 章节收集奖励的底色更深，勾和圆圈呈浅灰色。
    return float(score.max()) >= .64 or (center == 1405 and float(score.min()) <= -.64)


def _swarm_first_claimed(frame):
    """首通奖励格以白色圆圈和勾标记。逐个核实，避开下方的额外掉落。"""
    pattern = np.zeros((47, 47), np.uint8)
    cv2.circle(pattern, (23, 23), 17, 255, 2)
    cv2.polylines(pattern, [np.int32([(15, 21), (22, 28), (39, 11)])], False, 255, 4)
    for x in (1237, 1328, 1419, 1510):
        white = cv2.inRange(frame.crop((x-31, 293, x+31, 353)), (215, 215, 215), (255, 255, 255))
        if cv2.matchTemplate(white, pattern, cv2.TM_CCOEFF_NORMED).max() < .54:
            return False
    return True


def chapter_popup(frame):
    return (frame.has("章节收集奖励", area=(437, 239, 751, 326))
            and frame.has("收集章节", "收集全部章节", area=(399, 337, 900, 823), contains=True))


def chapter_rows(frame):
    for label in frame.texts((399, 337, 900, 823)):
        text = _clean(label.text)
        if text == "收集全部章节":
            yield "全部", label.point[1]
        elif text.startswith("收集章节") and (name := chapters.chapter_name(label.text)):
            yield name, label.point[1]


def trail_nodes(frame):
    """节点名称与状态相差约 42 像素。同一行有多列，不能仅按纵坐标配对。"""
    if not (frame.has(SWARM, area=(38, 18, 448, 131)) and frame.has("行者之道", area=(70, 210, 270, 340))):
        return
    for label in frame.texts((320, 255, 1610, 1003)):
        name = _clean(label.text).rstrip("!")
        if not re.fullmatch(r"[\u4e00-\u9fff]{4,17}", name) or name in ("已完成", "进行中", "未解锁"):
            continue
        x, y = label.point
        area = (x - 58, y + 23, x + 58, y + 60)
        status = frame.find("已完成", "进行中", "可领取", "领取奖励", "待领取", "已领取", area=area)
        if status:
            yield name, label.point, _clean(status.text)
        elif any(re.fullmatch(r"[√<《(1]*进行中[>》)]*", _clean(s.text)) for s in frame.texts(area)):
            # 动画两侧的箭头可能和橙色状态一起被识别成「(<进行中)」。
            yield name, label.point, "进行中"


def trail_detail(frame):
    """展开节点时，任务树左移，右侧显示任务名称、践行方式和激活奖励。"""
    if not (frame.has(SWARM, area=(38, 18, 448, 131))
            and frame.has("践行方式", area=(1050, 191, 1640, 349))
            and frame.has("激活奖励", area=(1050, 500, 1640, 792))):
        return None
    names = [_clean(label.text).rstrip("!") for label in frame.texts((1190, 116, 1815, 252))
             if len(label.text) >= 4 and label.text != "践行方式"]
    if len(names) != 1:
        return None
    rows = sorted((l.point[1], l.point[0], _clean(l.text)) for l in frame.texts((1130, 260, 1860, 458))
                  if l.text != "践行方式")
    # 践行方式、右对齐的进度数字、下方背景故事是三段不同的内容。
    result = ""
    for y, x, text in rows:
        # 右侧进度条前的菱形有时会被 OCR 读成减号。
        if x >= 1650 and (counter := re.fullmatch(r"[-−◆♦]?(\d+/\d+)", text)):
            result += f"（{counter[1]}）"
            break
        if y >= 395:
            break
        result += text
    return names[0], result[:115]


def _side_counts(frame, groups=None):
    groups = {} if groups is None else groups
    result = {}
    for label in frame.texts((48, 196, 412, 696)):
        section = _clean(label.text).replace("自定义般", "自定义骰").replace("自定义骰", "")
        if section not in (*GROUPS, "命途测试", "初级难题", "进阶难题"):
            continue
        y = label.point[1]
        for number in frame.texts((50, y + 17, 205, y + 54)):
            m = re.fullmatch(r"(\d{1,2})/(\d{1,2})", _clean(number.text))
            if not m:
                continue
            n, total = map(int, m.groups())
            if n <= total and total in TOTALS.get(section, {3}):
                if section in GROUPS:
                    groups[section] = n
                else:
                    result[section] = [n, total, False]
    if all(key in groups for key in GROUPS):
        result["测试"] = [sum(groups[key] for key in GROUPS), 12, False]
    return result


def _home_progress(frame):
    # 黄金与机械主页的当前值是大号白字，总数在右下角。全屏 OCR 常常只读出 /28。
    if not frame.has("解锁进度", area=(1190, 575, 1430, 685)):
        return None
    for item in frame.texts((1410, 540, 1550, 685)):
        text = _clean(item.text)
        if re.fullmatch(r"\d{1,2}/28", text):
            n = int(text.split("/")[0])
            return n if n <= 28 else None
        if text == "/28":
            from module.ocr import ocr

            result = ocr.recognize_multi_lines(frame.crop((1418, 536, 1522, 637)), recognition_only=True)
            for _, (value, confidence) in result or ():
                if confidence > .9 and re.fullmatch(r"\d{1,2}", value) and int(value) <= 28:
                    return int(value)
    return None


class Ledger:
    """按实际 UID 分开保存。未识别到 UID 时只做本次规划，不继承其他账号的状态。"""

    def __init__(self, root: Path, uid: str, mode: str):
        if mode not in SECTIONS:
            raise ValueError("请选择黄金与机械或寰宇蝗灾")
        self.mode = mode
        self.uid = str(uid or "")
        self._test_groups = None
        self.file = Path(root) / self.uid / f"{mode}.json" if re.fullmatch(r"[0-9]{1,16}", self.uid) else None
        self.party = ()
        if self.file and (party_file := self.file.with_name("party.json")).is_file():
            from .actions import Intervention
            try:
                names = json.loads(party_file.read_text(encoding="utf-8-sig"))
                if (not isinstance(names, list) or len(names) != 4
                        or not all(isinstance(n, str) and n.strip() for n in names) or len(set(names)) != 4):
                    raise ValueError()
                self.party = tuple(names)
            except (OSError, ValueError) as exc:
                raise Intervention("未能读取本账号的指定队伍，请检查 party.json 中的四个角色名。") from exc
        self.data = dict(uid=self.uid, mode=mode, runs=0, wins=0, counts={}, tests={}, advanced={}, paths={},
                         first_claims=[], cleared_levels=[], cleared=0, challenge=0, challenge_rows=[],
                         challenge_locked=False, trail="", journey={}, nodes={}, node_details={}, chapters={}, catalog={},
                         swarm_path_wins=[])
        if mode == SWARM:
            self.data.update(trail_points={}, locked_chapters=[], chapter_requirements={})
        else:
            self.data.update(secret_rows=[], secret_total=False, challenge_unlocked=False)
        if self.file and self.file.is_file():
            record = json.loads(self.file.read_text(encoding="utf-8"))
            if not isinstance(record, dict) or record.get("mode") != mode or record.get("uid") != self.uid:
                raise ValueError("扩展玩法进度与当前账号或玩法不符")
            self.data.update(record)
            # 旧版曾把「解锁所有秘闻」的总奖当作整栏已领。保留总奖，重新核实七个独立档位。
            if mode == GOLD and "secret_rows" not in record and self._claimed("秘闻"):
                self.data["secret_total"] = True
                self.data["counts"]["秘闻"][2] = False

    def _save(self):
        if self.file:
            atomic_json(self.file, self.data)

    @contextmanager
    def collect_test_groups(self):
        """同一轮奖励核对可合并多帧的四组骰子计数，不带入下一局或存档。"""
        self._test_groups = {}
        try:
            yield
        finally:
            self._test_groups = None

    def checkpoint(self, frame):
        """仅保存无玩法标题的扩展页上的控件特征，供同一账号短时间内接续。"""
        if not self.file or not self.account_matches(frame):
            return
        marks = self._marks(frame)
        if len(marks) >= 4:
            self.data["checkpoint"] = {"at": time.time(), "marks": sorted(marks)}
            self._save()

    @staticmethod
    def _marks(frame):
        if not frame.has("首领区域", "选择移动目标", "快速投掷", "选择祝福", "选择奇物", "选择效果目标", "选择生效目标",
                         "选择首领", "命途", "进入位面", "选择回响构音", "选择命途回响"):
            return set()
        return {_clean(l.text) for l in frame.texts((20, 20, 1900, 1010)) if re.search(r"[\u4e00-\u9fff]{2}", l.text)}

    def resume_matches(self, frame):
        saved = self.data.get("checkpoint")
        if not saved or not self.file or not self.account_matches(frame):
            return False
        other = self.file.with_name((GOLD if self.mode == SWARM else SWARM) + ".json")
        if not 0 <= time.time() - saved["at"] < 1800 or (other.exists() and other.stat().st_mtime > saved["at"]):
            return False
        marks, prior = self._marks(frame), {_clean(t) for t in saved["marks"]}
        return len(marks & prior) >= max(4, .8 * len(marks | prior))

    def _record(self, section, value, *, pending=False):
        # 另一视图只展示进度时，不应抹去在同进度下已核对的领奖信息。
        prev = self.data["counts"].get(section)
        if prev and prev[2] and prev[:2] == value[:2] and not pending:
            return
        self.data["counts"][section] = value

    def _record_row(self, section, field, name, remaining):
        self.data[field][name] = remaining
        if remaining and section in self.data["counts"]:
            self.data["counts"][section][2] = False

    def _record_first(self, level, claimed):
        self.data["cleared"] = max(level, self.data["cleared"])
        cleared, receipts = self.data["cleared_levels"], self.data["first_claims"]
        if level not in cleared:
            cleared.append(level)
        if claimed and level not in receipts:
            receipts.append(level)
        # 当前难度 V 的标记只能证明这一档。单页的部分证据也不应覆盖此前核实的总进度。
        if len(cleared) >= self.data["counts"].get("首通", [0])[0]:
            self._record("首通", [len(cleared), 5, set(receipts) == set(range(1, 6))])

    def record_trail_gift(self, name):
        if self.mode == SWARM and name in TRAIL_REWARDS:
            self.data["nodes"][name] = "已领取"
            self._save()

    def account_matches(self, frame, *, require_visible=False):
        if not self.file:
            return not require_visible
        visible = False
        for label in frame.texts((0, 1000, 410, 1080)):
            if match := re.fullmatch(r"UID:?(\d{8,12})", _clean(label.text), re.I):
                if match[1] != self.uid:
                    return False
                visible = True
        # 部分弹窗遮住 UID，正常流程由启动器核对登录状态。发生冲突后必须看到完整 UID。
        return visible or not require_visible

    def observe(self, frame):
        """读取当前画面。已通关、已完成和已领取分别处理。"""
        labels = sorted((*label.point, _clean(label.text)) for label in frame.labels)
        heading = "".join(t for x, y, t in labels if x < 1240 and y < 165)
        other = SWARM if self.mode == GOLD else GOLD
        if other in heading or "扩展装置" in heading:
            return
        if not self.account_matches(frame):
            return
        if self.mode == SWARM and chapter_popup(frame):
            self._read_chapters(frame)
            self._save()
            return
        if (self.mode == GOLD and frame.has("进度奖励", area=(400, 238, 730, 338))
                and frame.has("解锁所有秘闻", area=(417, 502, 815, 652), contains=True)):
            self._read_secrets(frame)
            self._save()
            return
        mode_page = self.mode in heading or any(t in heading for t in (
            ("黄金与机械", "神经网络", "自定义骰", "秘闻", "骰面图鉴") if self.mode == GOLD
            else ("行者之道", "觐见行迹", "寰宇蝗灾章节")
        ))
        index_page = catalog_page(frame, self.mode)
        reward_page = self.mode in heading and ("奖励一览" in heading or "玩法奖励" in heading)
        if not (mode_page or index_page):
            return

        before = json.dumps(self.data, sort_keys=True)
        if self.mode == SWARM:
            self.data["trail_points"].update(chapters.trail_points(frame))
            for name, _, status in trail_nodes(frame):
                if status == "已完成" and self.data["nodes"].get(name) == "已领取":
                    continue
                self.data["nodes"][name] = status
            if detail := trail_detail(frame):
                name, requirement = detail
                if requirement:
                    self.data["node_details"][name] = requirement
                if frame.has("已领取", area=(1175, 670, 1900, 1050)):
                    self.data["nodes"][name] = "已领取"
        if self.mode == GOLD and frame.has("骰面图鉴", area=(45, 20, 440, 120)):
            for label in frame.texts((1510, 30, 1840, 100)):
                if value := _counter("骰面图鉴", "骰面图鉴" + label.text.replace("已解锁", "")):
                    self._record("骰面图鉴", value)
        if mode_page and frame.has("解锁进度", area=(1440, 855, 1870, 1008), contains=True):
            name = "章节" if self.mode == SWARM else "秘闻"
            for part in frame.texts((1440, 905, 1830, 1010)):
                if re.fullmatch(r"\d{1,2}/\d{2}", part.text) and (progress := _counter(name, name + part.text)):
                    self._record(name, progress)
        if reward_page or (self.mode == SWARM and "行者之道远行" in heading):
            if self.mode == GOLD:
                for section, value in _side_counts(frame, self._test_groups).items():
                    self._record(section, value)
                if frame.has("初级难题", area=(42, 202, 417, 790)):
                    if frame.has("第五难度后解锁", area=(440, 155, 1810, 315), contains=True):
                        self.data["challenge_locked"] = True
                        self.data["challenge_unlocked"] = False
                    elif (frame.has("0/1", "已领取", "领取", area=(1650, 210, 1860, 1020))
                          or self.data["counts"].get("初级难题", [0])[0]):
                        self.data["challenge_locked"] = False
            rows = sorted((label.point[1], label.point[0], _clean(label.text))
                          for label in frame.texts((447, 209, 1340, 1025)))
            for y, _, text in rows:
                task = "".join(part for py, _, part in rows if abs(py - y) <= 40)
                if self.mode == GOLD and "通关" in text:
                    self._read_test(frame, task, y)
                elif self.mode == SWARM and ("命途" in text or "点亮" in text):
                    self._read_journey(frame, task, y)
        if mode_page and frame.has("下载初始角色", area=(1300, 880, 1830, 1040)):
            level = max((_level(t) for x, y, t in labels if x > 1130 and 85 <= y < 205), default=0)
            if level and frame.has("首次通关奖励", area=(1130, 200, 1800, 527)):
                claimed = frame.has("已领取", area=(1180, 330, 1870, 492))
                if self.mode == SWARM and frame.has(SWARM, area=(30, 12, 460, 124)):
                    self.data["first_page_seen"] = True
                    claimed = claimed or _swarm_first_claimed(frame)
                if claimed or frame.has("已通关", area=(1180, 230, 1870, 492)):
                    self._record_first(level, claimed)
        if self.mode == GOLD and mode_page and frame.has("自定义拼装", area=(300, 420, 875, 610)):
            amount = _home_progress(frame)
            if amount is not None:
                self._record("秘闻", [amount, 28, False])
        for x, y, text in labels:
            if not (25 < x < 1880 and 20 < y < 1030):
                continue
            row = _row(labels, x, y)
            for section in SECTIONS[self.mode]:
                if section in INDEX:
                    if index_page not in ("图鉴", section):
                        continue
                    if text == section[:2] and not row.startswith(section):
                        row = section + row[2:]
                elif not mode_page:
                    continue
                value = _counter(section, row)
                if value:
                    self._record(section, value, pending=row.endswith(UNCLAIMED))

            if y < 125:
                continue
            if mode_page and (level := _level(text)) and ("首次通关奖励已领取" in row or "已通关" in row):
                self._record_first(level, "首次通关奖励已领取" in row)
            if self.mode == SWARM and "行者之道" in heading and "远行" not in heading and _level(row):
                if re.search(r"未完成|进行中|[0-9]/[1-9]", row) and "已完成" not in row and "已领取" not in row:
                    self.data["trail"] = row[:100]
        if before != json.dumps(self.data, sort_keys=True):
            self._save()

    def _read_chapters(self, frame):
        locked = self.data["locked_chapters"]
        for name, y in chapter_rows(frame):
            area = (1308, y - 30, 1498, y + 30)
            if name == "全部":
                for label in frame.texts(area):
                    if progress := _counter("章节", "章节" + _clean(label.text)):
                        self._record("章节", progress)
            # 旧账本的 1 同时可能是待领奖。只凭「前往」或核实过的锁定详情安排解锁。
            if frame.has("领取", "领取奖励", "可领取", area=area):
                self._record_row("章节", "chapters", name, 1)
            elif frame.has("已领取", area=area) or _checkmark(frame, y, center=1405):
                self._record_row("章节", "chapters", name, 0)
            elif frame.has("前往", "未解锁", area=area):
                self._record_locked(name)
                continue
            else:
                continue
            if name in locked:
                locked.remove(name)

    def _record_locked(self, name):
        if self.data["chapters"].get(name) == 0:
            return
        self._record_row("章节", "chapters", name, 1)
        if name in CHAPTERS and name not in self.data["locked_chapters"]:
            self.data["locked_chapters"].append(name)

    def _read_secrets(self, frame):
        # 左侧总奖和右侧七档星琼分别领取，单独看到总奖不能证明逐档已领。
        area = (510, 745, 730, 813)
        count = "".join(_clean(l.text) for l in sorted(frame.texts((483, 440, 729, 550)), key=lambda l: l.point[0]))
        if progress := _counter("秘闻", "秘闻" + count):
            self._record("秘闻", progress)
        pending = frame.has("领取", "进行中", area=area)
        if pending:
            self.data["secret_total"] = False
        elif frame.has("已领取", area=area) and self._full("秘闻"):
            self.data["secret_total"] = True
        receipts = set(self.data["secret_rows"])
        for number, y in secret_rows(frame):
            if frame.has("领取", "进行中", area=(1320, y-30, 1495, y+30)):
                pending = True
                receipts.discard(number)
            elif number and _checkmark(frame, y, center=1405):
                receipts.add(number)
        self.data["secret_rows"] = sorted(receipts)
        if self._full("秘闻"):
            received = self.data["secret_total"] and receipts.issuperset(JADE_SECRETS) and not pending
            self._record("秘闻", [28, 28, received], pending=pending)

    def _read_test(self, frame, text, y):
        area = (1650, y - 40, 1860, y + 40)
        claimed = frame.has("已领取", area=area) or _checkmark(frame, y)
        level = re.search(r"难题(?:等级)?(?:大于等于|≥)?(\d{1,2})(?!\d)", text)
        if number := challenge_level(text):
            if not self.data["challenge_locked"] and frame.has("0/1", "未完成", area=area):
                self.data["challenge_unlocked"] = True
            if claimed or frame.has("领取", "可领取", area=area):
                self.data["challenge"] = max(self.data["challenge"], number)
                receipts = self.data["challenge_rows"]
                if claimed and number not in receipts:
                    receipts.append(number)
                if not claimed:
                    if number in receipts:
                        receipts.remove(number)
                    if "初级难题" in self.data["counts"]:
                        self.data["counts"]["初级难题"][2] = False
            return
        if level and int(level[1]) == 10 and re.search(r"[三3]个不同命途", text):
            if claimed or frame.has("0/3", "1/3", "2/3", area=area):
                self._record_row("进阶难题", "advanced", "不同命途", 0 if claimed else 10)
            return
        if not claimed and not frame.has("未完成", "0/1", "未达成", area=area):
            return
        if "自定义" in text:
            name = next((d for d in DICE if d in text), None)
            if name:
                key = "advanced" if level or "折磨" in text else "tests"
                self._record_row("进阶难题" if key == "advanced" else "测试", key, name,
                                 0 if claimed else _level(text) or (5 if key == "advanced" else TEST_LEVELS[name]))
        elif "命途" in text:
            name = next((p for p in GOLD_PATHS if p in text), None)
            if name:
                self._record_row("命途测试", "paths", name, 0 if claimed else _level(text) or 5)

    def _read_journey(self, frame, text, y):
        if "命途" in text and _level(text) == 5 and SWARM in text:
            name = next((path for path in SWARM_PATHS if path in text), None)
        elif "点亮" in text and "行者之道" in text:
            name = next((kind for kind in ("常规", "隐藏") if kind in text), None)
        else:
            return
        if not name:
            return
        area = (1650, y - 40, 1860, y + 40)
        if frame.has("已领取", area=area) or _checkmark(frame, y):
            self._record_row("远行", "journey", name, 0)
        elif frame.has("未完成", "0/1", "未达成", area=area):
            self._record_row("远行", "journey", name, 1)

    def _full(self, section):
        progress = self.data["counts"].get(section)
        return bool(progress and progress[0] == progress[1])

    def _catalog_tab(self, section):
        """事件、奇物有玩法分栏。空元组表示记录冲突，None 表示只有总图鉴可用。"""
        if section not in ("事件图鉴", "奇物图鉴"):
            return None
        rows = self.data["catalog"].get(section, {})
        kind = section[:2]
        pattern = rf"(?:模拟宇宙:?)?(?:{self.mode}[:的]?{kind}|{kind}[:(]?{self.mode}\)?)(?:图鉴)?"
        entries = [entry for title, entry in rows.items() if re.fullmatch(pattern, _clean(title))]
        if not entries:
            return None
        entry = entries[0]
        if (not isinstance(entry, list) or len(entry) != 3 or any(other != entry for other in entries)
                or type(entry[0]) is not int or type(entry[1]) is not int or type(entry[2]) is not bool):
            return ()
        done, total, received = entry
        overall = self.data["counts"].get(section)
        if (not 0 <= done <= total or not 2 <= total <= 999
                or overall and (done > overall[0] or total > overall[1])):
            return ()
        return done, total, received

    def _claimed(self, section):
        tab = self._catalog_tab(section)
        if tab is not None:
            return bool(tab and tab[0] == tab[1] and tab[2])
        if section in self.data["counts"]:
            if not self._full(section):
                return False
            if self.data["counts"][section][2] is True:
                return True
        if section == "命途测试":
            return all(self.data["paths"].get(p) == 0 for p in GOLD_PATHS)
        if section == "章节":
            return all(self.data["chapters"].get(name) == 0 for name in (*CHAPTERS, "全部"))
        if section == "初级难题":
            return self._full(section) and set(self.data["challenge_rows"]) == set(range(1, 13))
        if section == "进阶难题":
            # 进阶共有 13 项，另有一项要求 3 个不同命途在难题等级 10 以上通关。
            return self._full(section) and all(self.data["advanced"].get(k) == 0 for k in (*DICE, "不同命途"))
        if section == "远行":
            return all(self.data["journey"].get(k) == 0 for k in (*SWARM_PATHS, "常规", "隐藏"))
        return section == "测试" and all(self.data["tests"].get(die) == 0 for die in DICE)

    def _challenge_progress(self):
        # 通关高档可解锁低档，但每档是否已领要单独核实。
        return min(JADE_CHALLENGE, max(self.data["counts"].get("初级难题", [0])[0],
                                       self.data["challenge"], *self.data["challenge_rows"]))

    def _jade_claimed(self, section):
        if self._claimed(section):
            return True
        if section == "初级难题":
            return set(self.data["challenge_rows"]).issuperset(range(1, JADE_CHALLENGE + 1))
        if section == "行者之道":
            return all(self.data["nodes"].get(name) == "已领取" for name in TRAIL_REWARDS)
        return False

    def complete(self) -> bool:
        return bool(self.file and all(self._jade_claimed(section) for section in JADE_SECTIONS[self.mode]))

    def record_requirement(self, frame, name):
        if self.mode != SWARM or not self.account_matches(frame):
            return False
        condition = chapters.requirement(frame, name)
        if not condition:
            return False
        self._record_locked(name)
        self.data["chapter_requirements"][name] = list(condition)
        self._save()
        return True

    def chapter_targets(self):
        """按缺口和位面排序。达标只表示可以尝试，解锁仍要回奖励列表确认。"""
        if self.mode != SWARM or self._full("章节") or self._claimed("章节"):
            return []
        targets = []
        for name in self.data["locked_chapters"]:
            if name not in chapters.REQUIREMENTS or self.data["chapters"].get(name) != 1:
                continue
            points = self.data["trail_points"].get(name.rstrip("I"))
            if points is None:
                continue
            needed, plane = self.data["chapter_requirements"].get(name, chapters.REQUIREMENTS[name])
            targets.append((max(0, needed - points), plane, name, points, needed))
        return sorted(targets)

    def _chapter_goal(self, active, path):
        if self._full("章节") or self._claimed("章节"):
            return None
        if "序" in self.data["locked_chapters"]:
            return 1, path, "章节「序」，" + chapters.PROLOGUE
        targets = self.chapter_targets()
        if not targets:
            return None
        gap, plane, name, points, needed = targets[0]
        if not gap:
            # 按难度Ⅰ直达所需位面，不强制出战命途，也不据此修改领奖记录。
            return 1, path, f"章节「{name}」，行迹{points}/{needed}已达标，通关第{'一二三'[plane-1]}位面后核对"

        if not active or self._full("行者之道"):
            # 仅剩手动挑战或尚未读到常规节点时，沿途积累隐藏节点的抉择。
            # 仍然只看下次总览实读到的点数，绝不把出战或选择次数折算为行迹。
            preferred = name.rstrip("I")
            return 1, preferred, f"章节「{name}」还差{gap}点，优先在事件中积累「{preferred}」命途抉择"
        # 先找能一次补足点数的任务，缺少直接奖励时继续推进前置节点。
        options = []
        for gap, plane, name, points, needed in targets:
            for node in active:
                reward = TRAIL_REWARDS.get(node, {}).get(name.rstrip("I"), 0)
                if reward:
                    options.append((max(0, gap-reward), plane, gap, name, node))
        if options:
            _, _, gap, name, node = min(options)
            purpose = f"章节「{name}」还差{gap}点"
        else:
            node = active[self.data["runs"] % len(active)]
            purpose = "推进章节前置任务"
        if node in ("扑满大量争夺战", "忆泡泄露大灾变") and {"扑满大量争夺战", "忆泡泄露大灾变"}.issubset(active):
            return 3, "巡猎", f"{purpose}，行者之道，补回响构音和扑满信标，优先战斗区域"
        level, preferred, plan = TRAIL_PLANS.get(node, (1, "", ""))
        plan = self.data["node_details"].get(node) or plan
        return _level(plan) or level, preferred or path, f"{purpose}，行者之道，{node}，{plan}"

    def _gold_goal(self, path):
        runs, wins = self.data["runs"], self.data["wins"]
        counts = self.data["counts"]
        tests = self.data["tests"]
        missing = [d for d in DICE if tests.get(d, 1)] if not self._full("测试") else []
        pending = [d for d in missing if d in tests]
        progress = self._challenge_progress()
        # 初级难题已开放就不再冲普通Ⅴ。各档首通奖励仍须单独核实。
        cleared = (self._full("首通") or self.data["cleared"] == 5
                   or self.data["challenge_unlocked"] or progress > 0)
        # 奖励页始终未读到时，只按胜场试跑一轮，不据此确认解锁或领取。
        if wins >= len(DICE) and not pending and "测试" not in counts:
            missing = []
        secrets = not self._full("秘闻") and (wins < 14 or "秘闻" in counts)
        first = not cleared and (wins < 15 or self.data["challenge_locked"])
        challenge = cleared and progress < JADE_CHALLENGE and not self.data["challenge_locked"]
        # 若某颗骰子仍锁定，穿插推进秘闻、首通和初级难题。
        alternate = wins >= len(DICE) and (secrets or first or challenge)
        if missing and (not alternate or runs % 4 == 1):
            options = pending + [d for d in missing if d not in tests]
            die = options[(runs // 4 if alternate else runs) % len(options)]
            # 旧账本在没有读到任务门槛时默认填Ⅰ。至少达到该组门槛，不受命途测试影响。
            difficulty = max(TEST_LEVELS[die], tests.get(die, 0))
            target = f"测试「{die}」" + ("，按自我认知推荐区间收集秘闻" if secrets else "")
        elif secrets and (wins < 14 or runs % 4 == 0 or not (first or challenge)):
            difficulty, die, target = 4, "数据膨胀", "按自我认知推荐区间补秘闻和骰面图鉴"
        elif first:
            difficulty = min(5, max(wins, self.data["cleared"]) + 1)
            die, target = "公司时刻", f"难度{difficulty}首通"
        elif challenge:
            return dict(path=path, target=f"初级难题等级{progress + 1}", difficulty=5, die="公司时刻",
                        challenge=progress + 1)
        else:
            return None
        return dict(path=path, target=target, difficulty=difficulty, die=die, challenge=0)

    def _swarm_goal(self, path):
        runs = self.data["runs"]
        nodes, details = self.data["nodes"], self.data["node_details"]
        # 常规点亮只影响排程，不能代替额外奖励回执。31 项的总进度还包括隐藏节点。
        regular_done = (self._full("行者之道") or self.data["journey"].get("常规") == 0
                        or all(nodes.get(n) in ("已完成", "已领取", "待领取", "可领取", "领取奖励")
                               for n in TRAIL_REWARDS))
        active = [] if regular_done else sorted(
            name for name in TRAIL_PLANS if nodes.get(name) == "进行中" and "冒险" not in details.get(name, ""))
        trail = self.data["trail"]
        # 旧账本可能只记录了一行践行方式。冒险需手动，隐藏抉择只为章节补点。
        if regular_done or any(k in trail for k in ("冒险", "黑网大探险", "隐藏", "远行", "抉择", "点亮")):
            trail = ""
        missing = [level for level in range(1, 6) if level not in self.data["cleared_levels"]
                   and level not in self.data["first_claims"] and not self._full("首通")]
        if chapter := self._chapter_goal(active, path):
            difficulty, path, target = chapter
        elif self.data.get("first_page_seen") and missing:
            difficulty, path, target = missing[0], "毁灭", f"难度{missing[0]}首通，优先走向首领"
        elif active:
            node = active[runs % len(active)]
            difficulty, preferred, plan = TRAIL_PLANS[node]
            plan = details.get(node) or plan
            difficulty, path = _level(plan) or difficulty, preferred or path
            target = f"行者之道，{node}，{plan}"
            if node in ("生物学大爆炸", "银河最高消费记录") and {"生物学大爆炸", "银河最高消费记录"}.issubset(active):
                target = "行者之道，生物学大爆炸和银河最高消费记录，优先战斗区域并强化祝福"
        elif trail and _level(trail):
            difficulty = _level(trail)
            for keyword, preferred in (("扑满", "巡猎"), ("空白", "虚无"),
                                       ("碎片", "存护"), ("倒计时", "巡猎"), ("战斗", "毁灭")):
                if keyword in trail:
                    path = preferred
                    break
            target = f"行者之道，{trail}"
        elif missing and self.data["wins"] < 5:
            # 从未识别到首通页时，逐档尝试，不能每局都重复第一档。
            difficulty = next((n for n in missing if n > self.data["wins"]), missing[0])
            target = f"难度{difficulty}首通，同时推进「行者之道」"
        elif not self._full("章节") and not self._claimed("章节") and (
                self.data["locked_chapters"] or "章节" in self.data["counts"]):
            difficulty, target = 1, "按觐见行迹要求通过位面，解锁章节"
        else:
            return None
        if "有机情绪大发展时代" in target:
            # 该常规节点要求三种命途过Ⅴ。历史胜场仅帮助选命途，任务状态以节点为准。
            available = [p for p in PATHS if p not in self.data["swarm_path_wins"]] or PATHS
            path = available[runs % len(available)]
        return dict(path=path, target=target, difficulty=difficulty, die="", challenge=0)

    def _blessing_paths(self):
        overall = self.data["counts"].get("祝福图鉴")
        if not overall or overall[0] >= overall[1]:
            return []
        # 同一命途可能因装饰圆点多出旧记录。只用最高解锁数排程，不合并领奖凭据。
        gaps = {}
        for title, row in self.data["catalog"].get("祝福图鉴", {}).items():
            path = _clean(title).lstrip("。").removesuffix("的祝福")
            if path not in GOLD_PATHS or not isinstance(row, list) or len(row) != 3:
                continue
            done, total, _ = row
            if type(done) is int and type(total) is int and 0 <= done <= total:
                gaps[path] = min(gaps.get(path, total), total - done)
        paths = GOLD_PATHS if self.mode == GOLD else SWARM_PATHS
        missing = [p for p in paths if gaps.get(p)]
        if missing or sum(gaps.values()) >= overall[1] - overall[0]:
            return missing
        return [p for p in paths if p not in gaps]

    def goal(self) -> dict | None:
        """只有可通过对局推进的星琼目标才开局，缺领奖回执时留在局外核对。"""
        path = PATHS[self.data["runs"] % len(PATHS)]
        plan = self._gold_goal(path) if self.mode == GOLD else self._swarm_goal(path)
        if plan:
            return plan
        # 共享总数含其他玩法。事件和奇物只根据本玩法分栏的实际缺口排局。
        missing = [name for name in INDEX if (tab := self._catalog_tab(name)) and tab[0] < tab[1]]
        if paths := self._blessing_paths():
            path = paths[self.data["runs"] % len(paths)]
            missing.insert(0, "祝福图鉴")
        if not missing:
            return None
        return dict(path=path, target="补齐" + "、".join(missing), difficulty=1,
                    die="事件推演" if self.mode == GOLD else "", challenge=0)

    def finish_run(self, won: bool, *, swarm_path=None):
        self.data["runs"] += 1
        if won:
            self.data["wins"] += 1
            self.data["trail"] = ""
            if (self.mode == SWARM and swarm_path in SWARM_PATHS
                    and swarm_path not in self.data["swarm_path_wins"]):
                self.data["swarm_path_wins"].append(swarm_path)
        self._save()

    def summary(self) -> str:
        items = []
        for section in JADE_SECTIONS[self.mode]:
            if self._jade_claimed(section):
                items.append(section + "已领取")
            elif section == "初级难题":
                progress = self._challenge_progress()
                if progress or section in self.data["counts"]:
                    items.append(f"{section} {progress}/{JADE_CHALLENGE}" +
                                 (" 待核对领奖" if progress == JADE_CHALLENGE else ""))
                else:
                    items.append(section + "未核实")
            elif section == "行者之道":
                received = sum(self.data["nodes"].get(name) == "已领取" for name in TRAIL_REWARDS)
                items.append(f"行者之道常规节点已核实领奖 {received}/{len(TRAIL_REWARDS)}")
            elif (tab := self._catalog_tab(section)) is not None:
                if tab:
                    items.append(f"{section}（本玩法） {tab[0]}/{tab[1]}" + (" 待核对领奖" if tab[0] == tab[1] else ""))
                else:
                    items.append(section + "分栏进度待核实")
            elif value := self.data["counts"].get(section):
                items.append(f"{section} {value[0]}/{value[1]}" + (" 待核对领奖" if self._full(section) else ""))
            else:
                items.append(section + "未核实")
        prefix = "" if self.file else "未确认账号，进度仅本次有效。"
        if targets := self.chapter_targets():
            items.append("章节条件 " + "、".join(
                f"{name} {points}/{needed} 点（第{'一二三'[plane-1]}位面）"
                for _, plane, name, points, needed in targets))
        return f"{prefix}{self.mode}，已尝试 {self.data['runs']} 局。【星琼奖励】" + "，".join(items)
