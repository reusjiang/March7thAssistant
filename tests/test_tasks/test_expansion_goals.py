"""用游戏的 OCR 布局回放奖励判读，测试不连接游戏。"""

import json

from PIL import Image, ImageDraw
import pytest

from tasks.weekly.unknowable_ui import Frame, Label
from tools.expansion import rewards
from tools.expansion.goals import (CHAPTERS, DICE, GOLD, GROUPS, INDEX, Ledger, SECTIONS, SWARM,
                                   SWARM_PATHS, TRAIL_REWARDS)


def page(*rows, mode=GOLD):
    return Frame(Image.new("RGB", (1920, 1080)), (Label(t, (x, y)) for t, x, y in ((mode, 153, 52), *rows)))


def overview(*rows):
    return page(("奖励一览", 153, 79), ("测试", 714, 144), ("难题", 1206, 144), *rows)


def _gold_home(*rows):
    return page(("开始探索", 958, 812), ("自定义拼装", 603, 512), *rows)


def _gold_inputs(monkeypatch, *frames):
    inputs = []
    frames = iter(frames)
    monkeypatch.setattr(rewards, "observe", lambda: next(frames))
    monkeypatch.setattr(rewards, "click", lambda *p: inputs.append(p))
    monkeypatch.setattr(rewards, "key", lambda k: inputs.append(k))
    monkeypatch.setattr(rewards, "sleep", lambda _: None)
    monkeypatch.setattr(rewards, "drag", lambda *_: pytest.fail("没有可滚动的奖励列表"))
    return inputs


@pytest.mark.parametrize("stale,clicks", [(0, 1), (1, 1), (2, 2)])
def test_reward_transition_waits_then_retries_and_combines_sidebar(tmp_path, monkeypatch, stale, clicks):
    home = _gold_home(("玩法奖励", 128, 994))
    # 首帧只识别到信标组，第二帧缺少信标组。四组累计 1+2+0+1。
    first = overview(("信标·自定义骰", 153, 236), ("1/3", 94, 270))
    rest = overview(("区域·自定义骰", 153, 339), ("2/3", 94, 373),
                    ("知识·自定义骰", 153, 442), ("0/3", 94, 476),
                    ("异质·自定义骰", 153, 545), ("1/3", 94, 579))
    challenge = overview(("初级难题", 122, 236), ("0/12", 99, 270), ("未解锁", 1764, 326))
    inputs = _gold_inputs(monkeypatch, *([home]*stale), first, *([rest]*4), challenge, challenge, home)
    ledger = Ledger(tmp_path, "123456789", GOLD)
    assert rewards.audit(home, GOLD, ledger) is home
    assert inputs.count((128, 994)) == clicks
    assert inputs[-1] == "esc"
    assert ledger.data["counts"]["测试"] == [4, 12, False]
    assert not ledger._claimed("测试")


def test_incomplete_sidebar_cannot_reuse_another_audits_counts(tmp_path):
    ledger = Ledger(tmp_path, "123456789", GOLD)
    first = overview(("信标·自定义骰", 153, 236), ("1/3", 94, 270))
    rest = overview(("区域·自定义骰", 153, 339), ("2/3", 94, 373),
                    ("知识·自定义骰", 153, 442), ("0/3", 94, 476),
                    ("异质·自定义骰", 153, 545), ("1/3", 94, 579))
    with ledger.collect_test_groups():
        ledger.observe(first)
    with ledger.collect_test_groups():
        ledger.observe(rest)
    assert "测试" not in ledger.data["counts"]
    assert not set(GROUPS).intersection(ledger.data["counts"])


@pytest.mark.parametrize("labels,clicks", [
    ([], 0), ([("玩法奖励", 128, 994), ("未解锁", 136, 941)], 0), ([("玩法奖励", 128, 994)], 2),
])
def test_missing_locked_or_unresponsive_reward_entry_allows_exploration(tmp_path, monkeypatch, labels, clicks):
    home = _gold_home(*labels)
    inputs = _gold_inputs(monkeypatch, *([home]*4))
    ledger = Ledger(tmp_path, "123456789", GOLD)
    assert rewards.audit(home, GOLD, ledger) is home
    assert inputs == [(128, 994)] * clicks
    assert "测试" not in ledger.data["counts"]
    assert not ledger.complete()


def test_retry_uses_current_entry_and_refuses_changed_uid(tmp_path, monkeypatch):
    home = _gold_home(("玩法奖励", 128, 994))
    foreign = _gold_home(("玩法奖励", 128, 994), ("UID:987654321", 98, 1053))
    inputs = _gold_inputs(monkeypatch, home, foreign)
    with pytest.raises(rewards.Intervention, match="UID"):
        rewards.audit(home, GOLD, Ledger(tmp_path, "123456789", GOLD))
    assert inputs == [(128, 994)]


def test_dice_counts_and_checked_row(tmp_path):
    sidebar = [(group + "·自定义般", 153, 236 + 103*i) for i, group in enumerate(GROUPS)]
    sidebar.extend([(f"{int(i == 0)}/3", 94, 270 + 103*i) for i in range(4)])
    frame = overview(*sidebar, ("命途测试", 124, 648), ("0/9", 94, 682),
                     ("使用自定义般【行者共生】通关「模拟宇宙：黄金与机械」", 799, 267), ("0/1", 1762, 268),
                     ("使用自定义骰【扑满推演】通关「模拟宇宙：黄金与机械」", 798, 535))
    draw = ImageDraw.Draw(frame.image)
    draw.rectangle((1700, 490, 1830, 574), fill="gray")
    draw.ellipse((1743, 514, 1785, 556), outline="black", width=2)
    draw.line(((1752, 533), (1762, 543), (1785, 523)), fill="black", width=4)
    ledger = Ledger(tmp_path, "123456789", GOLD)
    ledger.observe(frame)
    assert ledger.goal()["die"] == "行者共生"
    assert "测试 1/12" in ledger.summary()
    assert "命途测试" not in ledger.summary()
    assert ledger.data["counts"]["命途测试"] == [0, 9, False]
    assert ledger.data["tests"]["扑满推演"] == 0
    ledger.observe(overview(("初级难题", 122, 236), ("0/12", 99, 270), ("进阶难题", 123, 340), ("0/13", 99, 373),
                            ("在折磨难度，难题等级大于等于1时通关", 704, 323), ("未解锁", 1764, 326)))
    assert "进阶难题" not in ledger.summary()
    assert "初级难题 0/6" in ledger.summary()
    assert not ledger.complete()


def test_partial_progress_and_different_accounts(tmp_path):
    ledger = Ledger(tmp_path, "123456789", GOLD)
    ledger.observe(page(("解锁进度", 1373, 637), ("4/28", 1503, 651), ("自定义拼装", 603, 512)))
    ledger.observe(page(("UID:987654321", 98, 1053), ("秘闻28/28已领取", 870, 353)))
    ledger.observe(page(("秘闻28/28已领取", 870, 353), mode=SWARM))
    ledger.observe(page(("秘闻1/1已领取", 870, 353)))
    ledger.finish_run(True)
    assert "秘闻 4/28" in Ledger(tmp_path, "123456789", GOLD).summary()
    assert "秘闻未核实" in Ledger(tmp_path, "987654321", GOLD).summary()
    assert "已尝试 0 局" in Ledger(tmp_path, "123456789", SWARM).summary()
    assert ledger.file.is_file()
    assert Ledger(tmp_path, "../x", GOLD).file is None


def test_counts_alone_cannot_confirm_receipt(tmp_path):
    ledger = Ledger(tmp_path, "123456789", GOLD)
    for kind, count in zip(SECTIONS[GOLD], (5, 28, 12, 9, 12, 13, 100, 200, 100, 150), strict=True):
        ledger.observe(page(("图鉴", 150, 83), (f"{kind}{count}/{count}", 500, 240)))
    assert not ledger.complete()
    assert "待核对领奖" in ledger.summary()


def test_all_explicit_claims_require_same_account(tmp_path):
    ledger = Ledger(tmp_path, "123456789", GOLD)
    for kind, count in zip(SECTIONS[GOLD], (5, 28, 12, 9, 12, 13, 100, 200, 100, 150), strict=True):
        ledger.observe(page(("图鉴", 150, 83), (f"{kind}{count}/{count}已领取", 500, 240)))
    assert Ledger(tmp_path, "123456789", GOLD).complete()
    assert not Ledger(tmp_path, "987654321", GOLD).complete()
    ledger.observe(page(("图鉴", 150, 83), ("事件图鉴149/150", 500, 240)))
    assert not ledger.complete()


def test_last_challenge_cannot_prove_earlier_claims(tmp_path):
    ledger = Ledger(tmp_path, "123456789", GOLD)
    for i in range(12, 0, -1):
        ledger.observe(overview(("初级难题", 122, 236), ("12/12", 99, 270),
                                (f"在折磨难度，难题等级大于等于{i}时通关", 703, 592), ("已领取", 1764, 594)))
        assert ledger._claimed("初级难题") is (i == 1)


def _jade_book(tmp_path, mode):
    ledger = Ledger(tmp_path, "123456789", mode)
    for name, total in zip(("首通", *INDEX), (5, 232, 112, 96)):
        ledger._record(name, [total, total, True])
    if mode == GOLD:
        ledger.data["counts"].update(秘闻=[28, 28, True], 测试=[12, 12, True], 骰面图鉴=[80, 80, True])
    else:
        ledger._record("章节", [13, 13, True])
    return ledger


def test_gold_six_receipts_finish_without_path_or_advanced_rewards(tmp_path):
    ledger = _jade_book(tmp_path, GOLD)
    for number in range(1, 7):
        assert ledger.goal()["challenge"] == number
        assert not ledger.complete()
        ledger.observe(overview(("初级难题", 122, 236), (f"{number}/12", 99, 270),
                                (f"在折磨难度，难题等级大于等于{number}时通关", 704, 323), ("已领取", 1764, 326)))
    assert not ledger._claimed("初级难题")
    assert ledger.complete() and ledger.goal() is None
    assert Ledger(tmp_path, ledger.uid, GOLD).complete()
    assert "初级难题已领取" in ledger.summary()


def test_open_challenge_row_and_pending_claim_do_not_repeat_cleared_runs(tmp_path):
    ledger = _jade_book(tmp_path, GOLD)
    del ledger.data["counts"]["首通"]
    ledger.data.update(wins=14, runs=14)
    first = ("初级难题", 122, 236), ("0/12", 99, 270), ("在折磨难度，难题等级大于等于1时通关", 704, 323)
    ledger.observe(overview(*first, ("0/1", 1764, 326)))
    assert ledger.goal()["challenge"] == 1
    ledger.observe(overview(*first, ("领取", 1764, 326)))
    assert ledger.goal()["challenge"] == 2
    assert not ledger.data["challenge_rows"] and not ledger._claimed("首通")


@pytest.mark.parametrize("source", ["counts", "challenge", "challenge_rows"])
def test_high_progress_skips_first_clear_and_materials_without_inventing_receipts(tmp_path, source):
    ledger = _jade_book(tmp_path, GOLD)
    ledger.data.update(wins=13, runs=13, challenge_locked=True, paths={"巡猎": 5}, advanced={"不同命途": 10})
    del ledger.data["counts"]["首通"]
    if source == "counts":
        ledger._record("初级难题", [10, 12, False])
    else:
        ledger.data[source] = 10 if source == "challenge" else [10]
    assert ledger.goal() is None
    assert "初级难题 6/6 待核对领奖" in ledger.summary()
    assert not ledger.complete() and not ledger._claimed("首通")
    ledger._record("祝福图鉴", [205, 232, False])
    plan = ledger.goal()
    assert plan["difficulty"] == 1 and plan["challenge"] == 0 and "祝福图鉴" in plan["target"]


@pytest.mark.parametrize("die,level", [("超距信标", 1), ("追猎", 2), ("投资出售", 3), ("数据膨胀", 4)])
def test_path_requirement_never_raises_dice_test_level(tmp_path, die, level):
    ledger = Ledger(tmp_path, "123456789", GOLD)
    ledger.data.update(tests={d: int(d == die) for d in DICE}, cleared=5, paths={"毁灭": 5})
    assert ledger.goal()["die"] == die
    assert ledger.goal()["difficulty"] == level


def test_secret_total_and_each_jade_tier_must_be_confirmed(tmp_path):
    ledger = Ledger(tmp_path, "123456789", GOLD)
    header = (("进度奖励", 525, 285), ("解锁所有秘闻后获得", 610, 598),
              ("28", 593, 490), ("/28", 659, 508), ("已领取", 612, 778))
    ledger.observe(page(*header))
    assert ledger._full("秘闻") and not ledger._claimed("秘闻")
    for number in (1, 5, 9, 13, 17, 21, 25):
        view = page(*header, (str(number), 840, 413), ("120", 960, 441))
        draw = ImageDraw.Draw(view.image)
        draw.ellipse((1384, 392, 1426, 434), outline="gray", width=2)
        draw.line(((1393, 411), (1403, 421), (1426, 400)), fill="gray", width=4)
        ledger.observe(view)
        assert ledger._claimed("秘闻") is (number == 25)
    ledger.observe(page(*header, ("9", 840, 413), ("领取", 1420, 414)))
    assert not ledger._claimed("秘闻")


def test_legacy_total_receipt_does_not_skip_unverified_tiers(tmp_path):
    ledger = _jade_book(tmp_path, GOLD)
    del ledger.data["secret_rows"], ledger.data["secret_total"]
    ledger._save()
    current = Ledger(tmp_path, ledger.uid, GOLD)
    assert current.data["secret_total"] and not current._claimed("秘闻")
    assert json.loads(ledger.file.read_text(encoding="utf-8"))["counts"]["秘闻"][2]


def test_swarm_regular_receipts_ignore_hidden_nodes_and_journey(tmp_path):
    ledger = _jade_book(tmp_path, SWARM)
    ledger.data.update(journey={"常规": 0, "隐藏": 1, "毁灭": 1}, trail="隐藏节点难度Ⅴ",
                       nodes={"隐藏行者之道": "进行中"}, node_details={"隐藏行者之道": "难度Ⅴ"})
    ledger._record("行者之道", [24, 31, False])
    assert not ledger.complete() and ledger.goal() is None
    for node in TRAIL_REWARDS:
        assert not ledger.complete()
        ledger.record_trail_gift(node)
    ledger.observe(_tree(("生物学大爆炸", 784, 565), ("已完成", 784, 607)))
    assert ledger.complete() and ledger.goal() is None
    assert not ledger._claimed("远行")
    assert "隐藏" not in ledger.summary()


@pytest.mark.parametrize("mode", [GOLD, SWARM])
def test_catalog_only_schedules_known_gaps_in_selected_mode(tmp_path, mode):
    ledger = _jade_book(tmp_path, mode)
    ledger._record("初级难题", [6, 12, False])
    ledger._record("事件图鉴", [68, 96, False])
    assert ledger.goal() is None
    tab = ledger.data["catalog"]["事件图鉴"] = {mode+"事件": [52, 62, False]}
    assert "事件图鉴" in ledger.goal()["target"] and ledger.goal()["difficulty"] == 1
    tab[mode+"事件"] = [62, 62, False]
    assert ledger.goal() is None and not ledger.complete()


@pytest.mark.parametrize("mode", [GOLD, SWARM])
def test_catalog_targets_missing_blessing_paths_available_in_mode(tmp_path, mode):
    ledger = _jade_book(tmp_path, mode)
    ledger._record("初级难题", [6, 12, False])
    ledger._record("祝福图鉴", [230, 232, False])
    tabs = ledger.data["catalog"]["祝福图鉴"] = {
        "巡猎的祝福": [23, 26, False], "。巡猎的祝福": [26, 26, False],
        "繁育的祝福": [25, 26, False], "智识的祝福": [23, 24, False],
    }
    assert ledger.goal()["path"] == "繁育"
    tabs["繁育的祝福"][0] = 26
    ledger._record("祝福图鉴", [231, 232, False])
    if mode == GOLD:
        assert ledger.goal()["path"] == "智识"
    else:
        assert ledger.goal() is None


def test_first_clear_requires_five_separate_receipts(tmp_path):
    ledger = Ledger(tmp_path, "123456789", GOLD)

    def inspect(difficulty, status):
        ledger.observe(page(("下载初始角色", 1541, 950), ("首次通关奖励", 1272, 368),
                            (f"难度{difficulty}", 1522, 132), (status, 1272, 406)))

    inspect("Ⅴ", "已通关")
    assert ledger.data["cleared"] == 5
    assert "首通 1/5" in ledger.summary()
    assert not ledger._claimed("首通")
    for number in ("Ⅴ", "Ⅴ", "Ⅰ", "Ⅱ", "Ⅲ"):
        inspect(number, "已领取")
        assert not ledger._claimed("首通")
    inspect("Ⅳ", "已领取")
    assert Ledger(tmp_path, "123456789", GOLD)._claimed("首通")


def test_repeat_progress_does_not_erase_or_invent_claims(tmp_path):
    ledger = Ledger(tmp_path, "123456789", GOLD)
    ledger.observe(overview(("命途测试9/9已领取", 611, 252)))
    ledger.observe(overview(("命途测试", 124, 648), ("9/9", 94, 682)))
    assert ledger._claimed("命途测试")
    ledger.observe(overview(("命途测试", 124, 648), ("9/9", 94, 682),
                            ("使用「巡猎」命途通关「模拟宇宙：黄金与机械」（第五难度及以上）", 935, 332),
                            ("0/1", 1764, 333)))
    assert not ledger._claimed("命途测试")


def test_simulated_universe_catalog_ignores_unrelated_pages_and_rows(tmp_path):
    ledger = Ledger(tmp_path, "123456789", GOLD)
    labels = (("图鉴", 153, 79), ("事件图鉴", 400, 320), ("125/125", 560, 324), ("已领取", 860, 320))
    for mode in ("其他玩法", SWARM, "差分宇宙", "不可知域"):
        ledger.observe(page(*labels, mode=mode))
    ledger.observe(page(("骰面图鉴", 150, 75), ("事件图鉴125/125已领取", 622, 346)))
    ledger.observe(page(("图鉴", 150, 75), ("事件图鉴125/1254已领取", 622, 346)))
    ledger.observe(page(("图鉴", 150, 75), ("事件图鉴1/1已领取", 622, 346)))
    assert "事件图鉴未核实" in ledger.summary()
    ledger.observe(page(*labels, mode="模拟宇宙"))
    assert ledger._claimed("事件图鉴")
    ledger.observe(page(("图鉴", 153, 79), ("事件图鉴125/125", 617, 348)))
    assert ledger._claimed("事件图鉴")
    ledger.observe(page(("图鉴", 153, 79), ("事件图鉴125/125待领取", 617, 348)))
    assert not ledger._claimed("事件图鉴")


def test_shared_catalog_returns_to_universe_and_verifies_claim(tmp_path, monkeypatch):
    ledger = Ledger(tmp_path, "123456789", SWARM)
    home = page(("图鉴", 600, 360), ("技能树", 750, 558), mode="模拟宇宙")
    catalog = page(("图鉴", 153, 79), ("奇物", 413, 340), mode="模拟宇宙")
    pending = page(("奇物图鉴", 153, 79), ("奇物图鉴80/80", 698, 233), ("一键领取", 1644, 993), mode="模拟宇宙")
    received = page(("奇物图鉴", 153, 79), ("奇物图鉴80/80已领取", 698, 233), mode="模拟宇宙")
    frames = iter((catalog, pending, pending, received, catalog, home))
    inputs = []
    monkeypatch.setattr(rewards, "observe", lambda: next(frames))
    monkeypatch.setattr(rewards, "click", lambda *p: inputs.append(p))
    monkeypatch.setattr(rewards, "key", lambda k: inputs.append(k))
    monkeypatch.setattr(rewards, "sleep", lambda _: None)
    assert rewards.audit_catalog(home, ledger) is home
    assert inputs == [(600, 360), (413, 340), (1644, 993), "esc", "esc"]
    assert ledger._claimed("奇物图鉴")
    assert not ledger.complete()


def test_advanced_needs_all_dice_and_three_paths(tmp_path):
    ledger = Ledger(tmp_path, "123456789", GOLD)
    for task in (*(f"使用自定义骰【{die}】" for die in DICE), "使用3个不同命途"):
        assert not ledger._claimed("进阶难题")
        ledger.observe(overview(("进阶难题", 123, 340), ("13/13", 99, 373),
                                (f"{task}在折磨难度，难题等级大于等于10时通关", 891, 593), ("已领取", 1764, 594)))
    assert ledger._claimed("进阶难题")
    assert not ledger._claimed("初级难题")
    assert not ledger._claimed("测试")


def test_wrong_uid_stops_initial_and_followup_clicks(tmp_path, monkeypatch):
    ledger = Ledger(tmp_path, "123456789", GOLD)
    claims = (("信标·自定义骰", 154, 236), ("使用自定义骰【扑满推演】通关「模拟宇宙：黄金与机械」", 799, 401),
              ("领取", 1763, 402))
    foreign = overview(*claims, ("UID:987654321", 98, 1053))
    monkeypatch.setattr(rewards, "click", lambda *_: pytest.fail("已切换账号仍在点击"))
    monkeypatch.setattr(rewards, "key", lambda *_: pytest.fail("已切换账号仍在按键"))
    monkeypatch.setattr(rewards, "observe", lambda: foreign)
    monkeypatch.setattr(rewards, "sleep", lambda _: None)
    for frame in (foreign, overview(*claims)):
        with pytest.raises(rewards.Intervention, match="UID"):
            rewards.audit(frame, GOLD, ledger)
    with pytest.raises(rewards.Intervention, match="UID"):
        rewards._arrive(GOLD, ledger, ())


@pytest.mark.parametrize("mode", [GOLD, SWARM])
def test_rotation_never_marks_all_claimed(tmp_path, mode):
    ledger = Ledger(tmp_path, "123456789", mode)
    ledger.finish_run(False)
    goals = []
    for _ in range(38):
        plans = ledger.goal()
        if plans is None:
            break
        assert 1 <= plans["difficulty"] <= 5
        assert 0 <= plans["challenge"] <= 6
        goals.append(plans)
        ledger.finish_run(True)
    if mode == GOLD:
        assert set(g["die"] for g in goals) == set(DICE)
        assert not any(g["challenge"] for g in goals)  # 胜场不能证明Ⅴ已通关
    else:
        assert [g["difficulty"] for g in goals] == [1, 2, 3, 4, 5]
    assert not ledger.complete() and ledger.goal() is None


def test_swarm_first_rewards_need_four_checks_and_override_repeat_wins(tmp_path):
    ledger = Ledger(tmp_path, "123456789", SWARM)
    ledger.data.update(wins=8, runs=8, nodes={"宇宙末日倒计时": "进行中"})
    for lvl in ("Ⅲ", "I", "Ⅱ"):
        view = page((f"模拟宇宙：寰宇蝗灾难度{lvl}", 1366, 120),
                    ("首次通关奖励", 1270, 254), ("下载初始角色", 1541, 962), mode=SWARM)
        draw = ImageDraw.Draw(view.image)
        for x in (1237, 1328, 1419, 1510):
            draw.ellipse((x-17, 306, x+17, 340), outline="white", width=2)
            draw.line([(x-8, 321), (x-1, 328), (x+16, 311)], fill="white", width=5)
            if x == 1419:
                before = list(ledger.data["first_claims"])
                ledger.observe(Frame(view.image.copy(), view.labels))
                assert ledger.data["first_claims"] == before
        ledger.observe(view)
    restored = Ledger(tmp_path, "123456789", SWARM)
    assert sorted(restored.data["first_claims"]) == [1, 2, 3]
    assert restored.goal()["difficulty"] == 4
    assert "首通" in restored.goal()["target"]
    assert not restored._claimed("首通")


def test_swarm_defers_adventure_without_marking_complete(tmp_path):
    ledger = Ledger(tmp_path, "123456789", SWARM)
    ledger.data["nodes"] = {"黑网大探险烁金风潮": "进行中", "另一个任务": "进行中", "生物学大爆炸": "进行中"}
    ledger.data["node_details"] = {"另一个任务": "前往冒险区域"}
    ledger.data["trail"] = "进入冒险区域并完成挑战"
    assert "生物学大爆炸" in ledger.goal()["target"]
    ledger.data["nodes"]["生物学大爆炸"] = "已完成"
    assert "冒险" not in ledger.goal()["target"]
    assert ledger.data["nodes"]["黑网大探险烁金风潮"] == "进行中"
    assert not ledger.complete()


def test_swarm_open_trial_takes_precedence(tmp_path):
    ledger = Ledger(tmp_path, "123456789", SWARM)
    ledger.observe(page(("行者之道", 142, 76), ("在难度Ⅳ或以上进入空白区域", 1170, 340),
                        ("0/3", 1710, 340), mode=SWARM))
    assert ledger.goal()["path"] == "虚无"
    assert ledger.goal()["difficulty"] == 4
    assert "空白" in ledger.goal()["target"]


def _tree(*rows):
    return page(("勤见行迹", 156, 80), ("行者之道", 170, 273),
                ("点亮「行者之道」，将自动提升「觐见行迹」点数", 961, 220), *rows, mode=SWARM)


def _chapters(*rows):
    return Frame(Image.new("RGB", (1920, 1080)), (Label(t, (x, y)) for t, x, y in
                (("章节收集奖励", 544, 286), *rows)))


def test_swarm_trail_multicolumn_and_node_selection(tmp_path, monkeypatch):
    frame = _tree(("克里珀信仰虚构危机", 958, 350), ("已完成", 958, 392),
                  ("生物学大爆炸", 784, 565), ("银河最高消费记录", 1135, 566),
                  ("进行中", 784, 607), ("进行中", 1136, 608), ("???", 954, 772))
    ledger = Ledger(tmp_path, "123456789", SWARM)
    ledger.observe(frame)
    assert ledger.goal()["path"] == "毁灭"
    assert "强化祝福" in ledger.goal()["target"] and "战斗" in ledger.goal()["target"]
    inputs = []
    monkeypatch.setattr(rewards, "click", lambda *p: inputs.append(p))
    monkeypatch.setattr(rewards, "observe", lambda: frame)
    monkeypatch.setattr(rewards, "sleep", lambda _: None)
    rewards._trail(frame, ledger)
    assert inputs == [(784, 435), (1135, 436)]
    ledger.observe(_tree(("生物学大爆炸", 784, 565), ("已完成", 784, 607),
                         ("银河最高消费记录", 1135, 566), ("已完成", 1136, 608),
                         ("交易所的守望者", 1093, 772), ("进行中", 1093, 814)))
    assert ledger.goal()["path"] == "记忆"
    assert ledger.goal()["difficulty"] == 2
    assert not ledger._claimed("行者之道")


def test_swarm_chapter_popup_has_no_mode_heading(tmp_path, monkeypatch):
    frame = _chapters(("收集全部章节", 487, 387), ("1/13", 1405, 388),
                      ("收集章节「存护I」", 518, 494), ("前往", 1418, 496),
                      ("收集章节「记忆I」", 518, 603), ("前往", 1418, 604))
    assert rewards._page(frame, SWARM) == "章节收集奖励"
    assert not rewards._page(frame, GOLD)
    ledger = Ledger(tmp_path, "123456789", SWARM)
    ledger.observe(frame)
    assert "章节 1/13" in ledger.summary()
    monkeypatch.setattr(rewards, "click", lambda *_: pytest.fail("不应点击前往"))
    assert rewards._claim(frame, SWARM, ledger) is frame
    assert not ledger._claimed("章节")


def test_swarm_chapter_ii_mixed_roman_numerals_are_not_chapter_i(tmp_path):
    ledger = Ledger(tmp_path, "123456789", SWARM)
    ledger.observe(_chapters(("收集章节「欢愉I」", 518, 389), ("已领取", 1405, 389),
                             ("收集章节「欢愉IⅡ」", 518, 603), ("前往", 1418, 604),
                             ("收集章节「记忆III」", 518, 716), ("前往", 1418, 716)))
    assert ledger.data["chapters"] == {"欢愉I": 0, "欢愉II": 1}


def test_swarm_node_detail_overrides_requirement_and_checks_claim(tmp_path, monkeypatch):
    ledger = Ledger(tmp_path, "123456789", SWARM)
    tree = _tree(("路易斯·弗莱明的皮靴", 784, 565), ("进行中", 784, 607))
    ledger.observe(tree)
    header = (("行者之道", 1234, 59), ("路易斯·弗莱明的皮靴", 1496, 217),
              ("践行方式", 1258, 288), ("累计2次在【交易】区域购买3个及以上商品（第三难", 1481, 336),
              ("度及以上）", 1266, 370), ("激活奖励", 1257, 684))
    detail = page(*header, mode=SWARM)
    assert rewards._page(detail, SWARM) == "节点详情"
    ledger.observe(detail)
    assert "交易" in ledger.goal()["target"]
    assert ledger.goal()["difficulty"] == 3
    assert ledger.goal()["path"] == "记忆"


def test_swarm_rubert_story_question_does_not_hide_real_confirmations():
    rows = (("鲁珀特三世正在路上", 1550, 194), ("践行方式", 1281, 253),
            ("进入【首领·虫群】区域时，倒计时恰好为0（第四难度及以上）", 1532, 289),
            ("它是否已在路上？", 1330, 504), ("激活奖励", 1280, 714))
    assert rewards._page(page(*rows, mode=SWARM), SWARM) == "节点详情"
    for text in ("是否确认购买？", "是否退出？", "是否", "取消", "它是否已在路上？"):
        assert not rewards._page(page(*rows, (text, 960, 504), mode=SWARM), SWARM)
    assert not rewards._page(page(*rows[1:], mode=SWARM), SWARM)


def test_swarm_counter_diamond_is_not_negative_progress(tmp_path):
    ledger = Ledger(tmp_path, "123456789", SWARM)
    detail = page(("化身闪鳞之彩", 1558, 195), ("践行方式", 1292, 253),
                  ("累计2次在同一次挑战中获得所有回响交错（第三难度及", 1544, 290),
                  ("以上)", 1280, 318), ("-1/2", 1830, 379), ("背景故事", 1532, 446),
                  ("激活奖励", 1280, 714), mode=SWARM)
    ledger.observe(detail)
    assert ledger.data["node_details"]["化身闪鳞之彩"] == "累计2次在同一次挑战中获得所有回响交错(第三难度及以上)（1/2）"


def test_swarm_chapter_receipts_include_total_reward(tmp_path):
    ledger = Ledger(tmp_path, "123456789", SWARM)
    assert len(CHAPTERS) == 13
    for name in CHAPTERS:
        ledger.observe(_chapters(("收集全部章节", 487, 387), ("13/13", 1405, 388),
                                 (f"收集章节「{name}」", 518, 494), ("已领取", 1418, 496)))
        assert not ledger._claimed("章节")
    ledger.observe(_chapters(("收集全部章节", 487, 387), ("已领取", 1405, 388)))
    assert Ledger(tmp_path, "123456789", SWARM)._claimed("章节")
    ledger.observe(_chapters(("收集章节「存护Ⅰ」", 518, 494), ("领取", 1418, 496)))
    assert not ledger._claimed("章节")


def test_chapter_light_checkmark_does_not_cover_other_rows(tmp_path):
    frame = _chapters(("收集章节「序」", 494, 696), ("收集章节「记忆Ⅰ」", 518, 804))
    draw = ImageDraw.Draw(frame.image)
    draw.ellipse((1384, 675, 1426, 717), outline="gray", width=2)
    draw.line(((1393, 694), (1403, 704), (1426, 684)), fill="gray", width=4)
    ledger = Ledger(tmp_path, "123456789", SWARM)
    ledger.observe(frame)
    assert ledger.data["chapters"] == {"序": 0}
    assert not ledger._claimed("章节")


def test_completed_node_red_dot_rechecked_after_opening_animation(tmp_path, monkeypatch):
    def tree(y):
        frame = _tree(("银河最高消费记录", 1133, y), ("已完成", 1133, y+41))
        ImageDraw.Draw(frame.image).ellipse((1172, y-51, 1194, y-29), fill="red")
        return frame
    stable = tree(536)
    inputs = []
    monkeypatch.setattr(rewards, "observe", lambda: stable)
    monkeypatch.setattr(rewards, "sleep", lambda _: None)
    monkeypatch.setattr(rewards, "click", lambda *xy: inputs.append(xy))
    rewards._trail(tree(566), Ledger(tmp_path, "123456789", SWARM))
    assert inputs == [(1133, 406)]


@pytest.mark.parametrize("second", ["一致", "无红点", "换节点"])
def test_swarm_extra_gift_requires_same_node_and_icon(tmp_path, monkeypatch, second):
    def detail(name, notified):
        frame = page(("行者之道", 1258, 68), (name, 1550, 195), ("践行方式", 1281, 253),
                     ("累计完成6个【战斗】区域", 1378, 289), ("激活奖励", 1280, 714), ("额外奖励", 1319, 906),
                     mode=SWARM)
        draw = ImageDraw.Draw(frame.image)
        draw.ellipse((1795, 955, 1853, 1013), fill="gold")
        draw.rectangle((1815, 975, 1833, 993), fill="black")
        if notified:
            draw.ellipse((1836, 948, 1860, 972), fill="red")
        return frame

    ledger = Ledger(tmp_path, "123456789", SWARM)
    inputs = []
    frame = detail("银河最高消费记录", True)
    current = detail("生物学大爆炸" if second == "换节点" else "银河最高消费记录", second != "无红点")
    frames = iter((current, detail("银河最高消费记录", False)))
    monkeypatch.setattr(rewards, "observe", lambda: next(frames))
    monkeypatch.setattr(rewards, "sleep", lambda _: None)
    monkeypatch.setattr(rewards, "click", lambda *xy: inputs.append(xy) or True)
    if second == "一致":
        rewards._claim(frame, SWARM, ledger)
        assert inputs == [(1824, 984)]
    else:
        with pytest.raises(rewards.Intervention, match="额外奖励"):
            rewards._claim(frame, SWARM, ledger)
        assert not inputs


def test_chapter_claim_rechecks_sibling_row(tmp_path, monkeypatch):
    ledger = Ledger(tmp_path, "123456789", SWARM)
    pending = _chapters(("收集章节「存护Ⅰ」", 518, 494), ("领取", 1418, 496))
    moved = _chapters(("收集章节「记忆I」", 518, 494), ("领取", 1418, 496))
    received = _chapters(("收集章节「存护Ⅰ」", 518, 494), ("已领取", 1418, 496))
    frames = iter((moved, pending, pending, received))
    inputs = []
    monkeypatch.setattr(rewards, "observe", lambda: next(frames))
    monkeypatch.setattr(rewards, "click", lambda *p: inputs.append(p))
    monkeypatch.setattr(rewards, "sleep", lambda _: None)
    assert rewards._claim(pending, SWARM, ledger) is pending
    assert not inputs
    assert rewards._claim(pending, SWARM, ledger) is received
    assert inputs == [(1418, 496)]
    assert ledger.data["chapters"] == {"存护I": 0}


def test_stalled_gold_test_and_locked_challenge_do_not_block_first_clear(tmp_path):
    ledger = Ledger(tmp_path, "123456789", GOLD)
    ledger.observe(overview(("命途测试", 124, 648), ("0/9", 94, 682),
                            ("使用自定义般【行者共生】通关「模拟宇宙：黄金与机械」", 799, 267), ("0/1", 1762, 268),
                            ("使用「巡猎」命途通关「模拟宇宙：黄金与机械」（第五难度及以上）", 935, 532),
                            ("0/1", 1764, 533)))
    ledger.observe(overview(("初级难题", 122, 236), ("0/12", 99, 270),
                            ("完成「模拟宇宙：黄金与机械」第五难度后解锁", 1188, 226),
                            ("在折磨难度，难题等级大于等于1时通关", 704, 323), ("未解锁", 1764, 326)))
    plans = []
    for _ in range(19):
        plans.append(ledger.goal())
        ledger.finish_run(True)
    assert any("首通" in plan["target"] for plan in plans)
    assert not any(plan["challenge"] for plan in plans)
    assert len({plan["die"] for plan in plans}) >= 3
    ledger.observe(overview(("初级难题", 122, 236), ("1/12", 99, 270),
                            ("在折磨难度，难题等级大于等于1时通关", 704, 323), ("已领取", 1764, 326)))
    assert ledger.goal()["challenge"] == 2


def test_swarm_after_first_claims_prefers_regular_trail_and_ignores_journey(tmp_path):
    ledger = Ledger(tmp_path, "123456789", SWARM)
    ledger.data["first_page_seen"] = True
    ledger.data["nodes"]["生物学大爆炸"] = "进行中"
    for level in range(1, 6):
        ledger._record_first(level, True)
    ledger.finish_run(True, swarm_path="毁灭")
    assert ledger.goal()["difficulty"] == 1
    assert "生物学大爆炸" in ledger.goal()["target"]
    ledger.finish_run(False, swarm_path="巡猎")
    assert ledger.data["swarm_path_wins"] == ["毁灭"]
    assert ledger.data["journey"] == {}
    assert not ledger._claimed("远行")
    ledger.data["journey"]["记忆"] = 1
    assert ledger.goal()["path"] == "毁灭"
    ledger.data["nodes"] = {"有机情绪大发展时代": "进行中"}
    first = ledger.goal()
    assert first["difficulty"] == 5 and first["path"] != "毁灭"
    ledger.finish_run(True, swarm_path=first["path"])
    assert ledger.goal()["path"] not in ("毁灭", first["path"])
    assert "远行" not in ledger.summary()


def test_stalled_swarm_trial_does_not_rotate_journey(tmp_path):
    ledger = Ledger(tmp_path, "123456789", SWARM)
    ledger.observe(page(("行者之道·远行", 171, 78),
                        ("使用「巡猎」命途完成「模拟宇宙：寰宇蝗灾」第五难度", 819, 327),
                        ("0/1", 1764, 328), mode=SWARM))
    ledger.observe(page(("行者之道", 142, 76), ("在难度Ⅳ或以上进入空白区域", 1170, 340),
                        ("0/3", 1710, 340), mode=SWARM))
    plans = []
    for _ in range(16):
        plans.append(ledger.goal())
        ledger.finish_run(False)
    assert all("空白" in plan["target"] and plan["difficulty"] == 4 for plan in plans)


def test_swarm_journey_requires_eight_paths_and_both_trails(tmp_path):
    ledger = Ledger(tmp_path, "123456789", SWARM)
    for path in SWARM_PATHS:
        ledger.observe(page(("行者之道·远行", 171, 78),
                            (f"使用「{path}」命途完成「模拟宇宙：寰宇蝗灾」第五难度", 819, 327),
                            ("0/1", 1764, 328), mode=SWARM))
        assert "首通" in ledger.goal()["target"]
        assert ledger.goal()["difficulty"] == 1
        ledger.observe(page(("行者之道·远行", 171, 78),
                            (f"使用「{path}」命途完成「模拟宇宙：寰宇蝗灾」第五难度", 819, 327),
                            ("已领取", 1764, 328), mode=SWARM))
    for trail in ("常规", "隐藏"):
        assert not ledger._claimed("远行")
        ledger.observe(page(("行者之道·远行", 171, 78),
                            (f"点亮所有{trail}的【行者之道】", 792, 327), ("已领取", 1764, 328), mode=SWARM))
    assert ledger._claimed("远行")
    assert not ledger.complete()


def test_path_test_does_not_override_secrets(tmp_path):
    ledger = Ledger(tmp_path, "123456789", GOLD)
    ledger.observe(overview(("测试12/12", 612, 223), ("命途测试", 123, 648),
                            ("使用「巡猎」命途通关「模拟宇宙：黄金与机械」（第五难度及以上）", 935, 332),
                            ("0/1", 1764, 333)))
    assert "秘闻" in ledger.goal()["target"]
    assert ledger.goal()["difficulty"] == 4


def test_unrecognized_or_foreign_page_never_clicks(tmp_path, monkeypatch):
    monkeypatch.setattr(rewards, "click", lambda *_: pytest.fail("未确认页面仍在点击"))
    monkeypatch.setattr(rewards, "key", lambda *_: pytest.fail("未确认页面仍在按键"))
    ledger = Ledger(tmp_path, "123456789", GOLD)
    for frame in (page(("领取", 1730, 400)), page(("奖励一览", 152, 79), ("领取", 1730, 400), mode=SWARM)):
        with pytest.raises(rewards.Intervention):
            rewards.audit(frame, GOLD, ledger)


def test_claim_verifies_dialog_and_returns_home(tmp_path, monkeypatch):
    ledger = Ledger(tmp_path, "123456789", GOLD)
    home = page(("开始探索", 958, 812), ("自定义拼装", 603, 512), ("玩法奖励", 128, 993))
    task = (("信标·自定义骰", 154, 236), ("使用自定义骰【扑满推演】通关「模拟宇宙：黄金与机械」", 799, 401))
    listing = overview(*task, ("领取", 1763, 402))
    collected = overview(*task, ("已领取", 1763, 402))
    popup = page(("获得物品", 960, 303), ("点击空白处关闭", 960, 906))
    difficulty = overview(("初级难题", 122, 236), ("未解锁", 1764, 326))
    frames = iter((listing, listing, listing, popup, collected, collected, difficulty, difficulty, home))
    inputs = []
    monkeypatch.setattr(rewards, "click", lambda *p: inputs.append(p))
    monkeypatch.setattr(rewards, "key", lambda k: inputs.append(k))
    monkeypatch.setattr(rewards, "drag", lambda *p: inputs.append("drag"))
    monkeypatch.setattr(rewards, "observe", lambda: next(frames))
    monkeypatch.setattr(rewards, "sleep", lambda _: None)
    assert rewards.audit(home, GOLD, ledger) is home
    assert (1763, 402) in inputs
    assert (960, 906) in inputs
    assert inputs[-1] == "esc"
    assert not ledger.complete()
