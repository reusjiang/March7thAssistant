"""离线回放混合奖励列表，验证只点击能确认含星琼的行。"""

from PIL import Image
import pytest

from tasks.weekly.unknowable_ui import Frame, Label
from tools.expansion import rewards
from tools.expansion.goals import GOLD, GROUPS, Ledger, SWARM


def view(*rows):
    return Frame(Image.new("RGB", (1920, 1080)), (Label(text, (x, y)) for text, x, y in rows))


def overview(*rows):
    return view((GOLD, 153, 52), ("奖励一览", 153, 79), ("测试", 714, 144), ("难题", 1206, 144), *rows)


def inputs(monkeypatch, *frames):
    actions = []
    frames = iter(frames)
    monkeypatch.setattr(rewards, "observe", lambda: next(frames))
    monkeypatch.setattr(rewards, "click", lambda *p: actions.append(p) or True)
    monkeypatch.setattr(rewards, "drag", lambda *p: actions.append(p))
    monkeypatch.setattr(rewards, "sleep", lambda _: None)
    return actions


def test_audit_skips_material_categories(tmp_path, monkeypatch):
    tests = overview(*[(group + "·自定义骰", 154, 236 + 103*i) for i, group in enumerate(GROUPS)],
                     ("命途测试", 124, 648))
    challenges = overview(("初级难题", 123, 236), ("进阶难题", 123, 340), ("未解锁", 1764, 326))
    actions = inputs(monkeypatch, *([tests]*4), challenges, challenges)
    rewards._gold(tests, Ledger(tmp_path, "123456789", GOLD))
    assert actions == [(154, 236), (154, 339), (154, 442), (154, 545), (1206, 144), (123, 236)]
    actions.clear()
    home = view((SWARM, 164, 80), ("开始探索", 958, 812), ("玩法奖励", 128, 993))
    assert rewards.audit(home, SWARM, Ledger(tmp_path, "123456789", SWARM)) is home
    assert not actions


@pytest.mark.parametrize("side,task,allowed", [
    ("信标·自定义骰", "使用自定义般【公司时刻】通关「模拟宇宙：黄金与机械」（第四难度及以上）", True),
    ("命途测试", "使用「巡猎」命途通关「模拟宇宙：黄金与机械」（第五难度及以上）", False),
    ("初级难题", "在折磨难度，难题等级大于等于6时通关", True),
    ("初级难题", "在折磨难度，难题等级大于等于7时通关", False),
    ("进阶难题", "使用自定义骰【公司时刻】在折磨难度，难题等级大于等于10时通关", False),
    ("初级难题", "难题等级", False),
])
def test_direct_entry_requires_eligible_task_on_same_row(tmp_path, monkeypatch, side, task, allowed):
    base = ((side, 123, 236), (task, 843, 267), ("一键领取", 1640, 955))
    frame = overview(*base, ("领取", 1778, 268))
    actions = inputs(monkeypatch, frame, overview(*base))
    rewards._claim(frame, GOLD, Ledger(tmp_path, "123456789", GOLD))
    assert actions == ([(1778, 268)] if allowed else [])


def test_challenge_changes_under_same_button(tmp_path, monkeypatch):
    def screen(level):
        return overview(("初级难题", 123, 236), (f"在折磨难度，难题等级≥{level}时通关", 704, 267), ("领取", 1778, 268))

    moved = screen(7)
    actions = inputs(monkeypatch, moved, moved)
    assert rewards._claim(screen(6), GOLD, Ledger(tmp_path, "123456789", GOLD)) is moved
    assert not actions


def test_six_verified_challenges_skip_remaining_material_pages(tmp_path, monkeypatch):
    frame = overview(("初级难题", 123, 236), ("在折磨难度，难题等级≥7时通关", 704, 267), ("领取", 1778, 268))
    ledger = Ledger(tmp_path, "123456789", GOLD)
    ledger.data["challenge_rows"] = [1, 2, 3, 4, 5, 6]
    actions = inputs(monkeypatch)
    assert rewards._list(frame, GOLD, ledger) is frame
    assert not actions


def test_secret_scroll_past_material_and_use_amount_when_number_missing(tmp_path, monkeypatch):
    title = (("进度奖励", 529, 287), ("解锁所有秘闻后获得", 611, 599))
    first = view(*title, ("14", 840, 413), ("领取", 1421, 414), ("30", 960, 441))
    rows = (*title, ("16", 840, 413), ("领取", 1421, 414), ("120", 961, 578), ("进行中", 1406, 686))
    second = view(*rows, ("领取", 1421, 550))
    actions = inputs(monkeypatch, second, second, view(*rows))
    rewards._list(first, GOLD, Ledger(tmp_path, "123456789", GOLD))
    assert actions == [(1190, 733, 1190, 453), (1421, 550)]


def test_secret_total_is_independent_of_tier_28(tmp_path, monkeypatch):
    rows = (("进度奖励", 529, 287), ("解锁所有秘闻后获得", 611, 599), ("28", 839, 754), ("领取", 1420, 755))
    frame = view(*rows, ("领取", 616, 778))
    actions = inputs(monkeypatch, frame, view(*rows, ("已领取", 612, 778)))
    rewards._claim(frame, GOLD, Ledger(tmp_path, "123456789", GOLD))
    assert actions == [(616, 778)]


def test_swarm_skips_journey_and_hidden_gifts(tmp_path, monkeypatch):
    actions = inputs(monkeypatch)
    ledger = Ledger(tmp_path, "123456789", SWARM)
    for labels in [(("奖励一览", 153, 79),), (("行者之道·远行", 171, 78),),
                   (("隐藏节点", 1550, 195), ("践行方式", 1281, 253), ("激活奖励", 1280, 714))]:
        frame = view((SWARM, 153, 52), *labels, ("领取", 1778, 968), ("一键领取", 1678, 910))
        assert rewards._page(frame, SWARM)
        assert rewards._claim(frame, SWARM, ledger) is frame
    assert not actions


@pytest.mark.parametrize("received", [True, False])
def test_trail_gift_only_recorded_on_reward_popup(tmp_path, monkeypatch, received):
    ledger = Ledger(tmp_path, "123456789", SWARM)
    home = view((SWARM, 164, 80), ("开始探索", 958, 812), ("玩法奖励", 128, 993))
    popup = view(("获得物品", 960, 290), ("点击空白处关闭", 918, 873))
    inputs(monkeypatch, popup if received else home, home)
    rewards._arrive(SWARM, ledger, {"主页"}, node_reward="生物学大爆炸")
    assert (Ledger(tmp_path, "123456789", SWARM).data["nodes"].get("生物学大爆炸") == "已领取") is received
