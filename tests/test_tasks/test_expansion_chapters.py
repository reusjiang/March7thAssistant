"""寰宇蝗灾的解锁条件、行迹点数和出战命途必须分别核对。"""

from unittest.mock import Mock

import pytest
from PIL import Image

from tasks.weekly.unknowable_ui import Frame, Label
from tools.expansion import chapters, rewards
from tools.expansion.goals import GOLD, SWARM, Ledger, chapter_rows, trail_detail, trail_nodes


def view(*rows):
    return Frame(Image.new("RGB", (1920, 1080)), (Label(text, (x, y)) for text, x, y in rows))


def overview(*rows):
    return view((SWARM, 156, 52), ("勤见行迹", 158, 80), ("行者之道", 169, 274),
                ("点亮「行者之道」，将自动提升「觐见行迹」点数", 960, 896), *rows)


def listing(*rows):
    return view(("章节收集奖励", 544, 286), ("收集全部章节", 488, 387), ("6/13", 1405, 388), *rows)


def star_map(name="欢愉I", locked=True):
    screen = view(("模拟宇宙", 142, 52), (SWARM, 148, 80), (name, 501, 600),
                  ("解锁进度", 1668, 916), ("6/13", 1691, 962))
    if locked:
        screen.image.paste(Image.fromarray(chapters._padlocks()[2]), (471, 752))
    return screen


def detail(path="欢愉", number=8, plane="二", *extra):
    return view(("？？？", 812, 416), (f"觐见行迹中「{path}」的点数达到{number}及以上时通关第{plane}位面解锁", 1108, 456),
                ("点击空白处关闭", 960, 802), *extra)


def test_all_chapter_requirements():
    assert "实验教学（其二）" in chapters.PROLOGUE
    assert chapters.REQUIREMENTS == {
        "虚无I": (6, 1), "毁灭II": (5, 1),
        "存护I": (8, 2), "记忆I": (2, 2), "毁灭I": (3, 2), "欢愉I": (8, 2), "丰饶I": (5, 2),
        "欢愉II": (10, 2), "记忆II": (7, 2),
        "巡猎I": (2, 3), "存护II": (13, 3), "丰饶II": (8, 3),
    }
    assert "巡猎II" not in chapters.CHAPTERS
    assert list(chapter_rows(listing(("收集章节「存护ⅡI」", 518, 493), ("收集章节「虚无1」", 518, 604),
                                     ("收集章节「巡猎Ⅱ」", 518, 712)))) == [("全部", 387), ("存护II", 493), ("虚无I", 604)]


def test_points_from_overview_only_and_uid_isolation(tmp_path):
    current = Ledger(tmp_path, "123456789", SWARM)
    current.observe(overview(("欢愉", 1209, 779), ("5", 1159, 778), ("存护", 711, 780), ("21", 761, 780),
                             ("虚无", 712, 377), ("0", 761, 376), ("12", 1246, 578)))
    current.observe(overview(("欢愉", 1209, 779), ("9", 1159, 778), ("UID:223456789", 94, 1050)))
    current.observe(view((SWARM, 146, 52), ("觐见行迹", 156, 80), ("行者之道", 170, 273),
                         ("点亮「行者之道」", 961, 196), ("欢愉", 1209, 779), ("10", 1159, 778)))
    assert Ledger(tmp_path, current.uid, SWARM).data["trail_points"] == {"欢愉": 5, "虚无": 0}
    assert not Ledger(tmp_path, "223456789", SWARM).data["trail_points"]
    assert not Ledger(tmp_path, current.uid, GOLD).chapter_targets()


def test_points_local_ocr_requires_confidence_and_path(monkeypatch):
    from module.ocr import ocr
    screen = overview(("记忆", 622, 578), ("巡猎", 1210, 380))
    for x, y in ((672, 578), (1159, 379), (960, 291)):
        screen.image.paste("white", (x-3, y-5, x+3, y+5))
    read = Mock(side_effect=[[(None, ("2", .81))], [(None, ("4", .99))]])
    monkeypatch.setattr(ocr, "recognize_multi_lines", read)
    assert chapters.trail_points(screen) == {"记忆": 4}
    assert read.call_count == 2 and read.call_args.kwargs == {"recognition_only": True}


def test_lock_and_detail_require_same_path_and_real_lock(tmp_path):
    assert chapters.visible_locks(star_map("欢愉IⅡ")) == {"欢愉II": (501, 784)}
    assert not chapters.visible_locks(star_map(locked=False))
    assert not chapters.visible_locks(star_map("巡猎II"))
    assert not rewards._page(detail(), GOLD)
    assert rewards._page(detail(), SWARM) == "章节条件"
    assert not chapters.requirement(detail(), "记忆I")
    assert not chapters.requirement(detail(number=28), "欢愉I")
    assert not chapters.requirement(detail("欢愉", 8, "二", ("确认", 1060, 684)), "欢愉I")
    ledger = Ledger(tmp_path, "123456789", SWARM)
    assert not ledger.record_requirement(detail("欢愉", 8, "二", ("UID:223456789", 94, 1050)), "欢愉I")
    assert not ledger.record_requirement(detail(), "虚无I")
    assert not ledger.data["chapter_requirements"]


def test_win_never_changes_chapter_or_communing_points(tmp_path):
    ledger = Ledger(tmp_path, "123456789", SWARM)
    ledger.data["chapters"] = {"欢愉I": 1}  # 旧存档，可能只是未领
    ledger.observe(overview(("欢愉", 1209, 779), ("5", 1159, 778)))
    assert not ledger.chapter_targets()
    ledger.observe(listing(("收集章节「欢愉I」", 518, 493), ("前往", 1418, 496),
                           ("收集章节「欢愉Ⅱ」", 518, 603), ("前往", 1418, 604)))
    ledger.finish_run(True, swarm_path="欢愉")
    assert ledger.chapter_targets() == [(3, 2, "欢愉I", 5, 8), (5, 2, "欢愉II", 5, 10)]
    ledger.observe(overview(("欢愉", 1209, 779), ("8", 1159, 778)))
    assert "第二位面" in ledger.goal()["target"]
    assert ledger.goal()["path"] != "欢愉"
    ledger.finish_run(True, swarm_path="巡猎")
    assert ledger.chapter_targets()[0][0] == 0
    ledger.observe(listing(("收集章节「欢愉I」", 518, 493), ("领取", 1418, 496)))
    assert ledger.chapter_targets() == [(2, 2, "欢愉II", 8, 10)]
    assert ledger.data["chapters"]["欢愉I"] == 1
    ledger.observe(listing(("收集章节「欢愉I」", 518, 493), ("已领取", 1418, 496)))
    assert Ledger(tmp_path, ledger.uid, SWARM).data["chapters"]["欢愉I"] == 0


def test_closest_target_and_qualified_plane_take_precedence(tmp_path):
    ledger = Ledger(tmp_path, "123456789", SWARM)
    for level in range(1, 6):
        ledger._record_first(level, True)
    ledger.observe(listing(("收集章节「虚无I」", 518, 493), ("前往", 1418, 496),
                           ("收集章节「丰饶Ⅱ」", 518, 603), ("前往", 1418, 604)))
    ledger.observe(overview(("虚无", 712, 377), ("5", 761, 376), ("丰饶", 961, 255), ("7", 960, 290)))
    ledger.data["nodes"].update({"扑满大量争夺战": "进行中", "忆泡泄露大灾变": "进行中"})
    assert ledger.chapter_targets()[0] == (1, 1, "虚无I", 5, 6)
    assert "回响构音" in ledger.goal()["target"] and ledger.goal()["difficulty"] == 3
    ledger.observe(overview(("丰饶", 961, 255), ("8", 960, 290)))
    assert ledger.goal()["difficulty"] == 1 and "第三位面" in ledger.goal()["target"]
    assert "丰饶II" in ledger.goal()["target"] and "虚无I 5/6" in ledger.summary()
    ledger.observe(overview(("虚无", 712, 377), ("6", 761, 376)))
    assert "第一位面" in ledger.goal()["target"]
    ledger.data["counts"]["章节"] = [13, 13, False]
    assert not ledger.chapter_targets() and not ledger._claimed("章节")


def test_only_progress_and_requirement_are_saved():
    tree = view((SWARM, 146, 52), ("行者之道", 170, 273), ("扑满大量争夺战", 617, 538), ("(<进行中)", 617, 580))
    assert list(trail_nodes(tree)) == [("扑满大量争夺战", (617, 538), "进行中")]
    node = view((SWARM, 146, 52), ("忆泡泄露大灾变", 1548, 194), ("践行方式", 1280, 253),
                ("累计获得4个回响构音（第三难度及以上）", 1454, 290), ("3/4", 1815, 350),
                ("于「记忆」中求索", 1532, 417), ("激活奖励", 1280, 714))
    assert trail_detail(node) == ("忆泡泄露大灾变", "累计获得4个回响构音(第三难度及以上)（3/4）")


def test_locked_chapter_remains_priority_even_with_only_manual_node(tmp_path):
    ledger = Ledger(tmp_path, "123456789", SWARM)
    for level in range(1, 6):
        ledger._record_first(level, True)
    ledger.observe(listing(("收集章节「虚无I」", 518, 493), ("前往", 1418, 496)))
    ledger.observe(overview(("虚无", 712, 377), ("5", 761, 376)))
    ledger.data["nodes"]["黑网大探险烁金风潮"] = "进行中"
    plan = ledger.goal()
    assert "虚无I" in plan["target"] and "还差1点" in plan["target"]
    assert "冒险" not in plan["target"] and plan["difficulty"] == 1
    ledger.data["nodes"]["鲁珀特三世正在路上"] = "进行中"
    assert "鲁珀特" in ledger.goal()["target"] and ledger.goal()["difficulty"] == 4
    assert ledger.chapter_targets() == [(1, 1, "虚无I", 5, 6)]


def test_prefer_task_that_bridges_gap_without_crediting_predicted_rewards(tmp_path):
    ledger = Ledger(tmp_path, "123456789", SWARM)
    ledger.observe(listing(("收集章节「欢愉I」", 518, 493), ("前往", 1418, 496),
                           ("收集章节「记忆Ⅱ」", 518, 603), ("前往", 1418, 604)))
    ledger.observe(overview(("记忆", 622, 578), ("6", 672, 578), ("欢愉", 1209, 779), ("5", 1159, 778)))
    ledger.data["nodes"].update({"扑满大量争夺战": "进行中", "阅读星球的赎罪史": "进行中"})
    goal = ledger.goal()
    assert goal["difficulty"] == 3 and goal["path"] == "毁灭"
    assert "记忆II" in goal["target"] and "阅读星球的赎罪史" in goal["target"]
    ledger.finish_run(True, swarm_path="毁灭")
    assert ledger.data["trail_points"] == {"记忆": 6, "欢愉": 5}
    assert ledger.chapter_targets()[0] == (1, 2, "记忆II", 6, 7)


@pytest.mark.parametrize("drift", [0, -4, 5])
def test_follow_link_then_verify_lock_cache_and_close(tmp_path, monkeypatch, drift):
    ledger = Ledger(tmp_path, "123456789", SWARM)
    page = listing(("收集章节「欢愉I」", 518, 493), ("前往", 1418, 496))
    chart = star_map()
    clicks = []
    fresh = listing(("收集章节「欢愉I」", 518, 493+drift), ("前往", 1418, 496+drift))
    frames = iter([page, fresh, chart, chart, detail(), chart, page, page])
    monkeypatch.setattr(rewards, "observe", lambda: next(frames))
    monkeypatch.setattr(rewards, "sleep", lambda _: None)
    monkeypatch.setattr(rewards, "drag", lambda *args: True)
    # 后台点击返回 False 也可能已经打开弹窗。
    monkeypatch.setattr(rewards, "click", lambda *xy: clicks.append(xy) or False)
    assert rewards._chapters(star_map(locked=False), ledger) == page
    assert clicks == [(1790, 939), (1418, 496+drift), (501, 784), (960, 802), (1790, 939)]
    assert ledger.data["locked_chapters"] == ["欢愉I"]
    assert Ledger(tmp_path, ledger.uid, SWARM).data["chapter_requirements"] == {"欢愉I": [8, 2]}
    assert rewards._inspect_locks(chart, ledger, set()) == chart
    assert len(clicks) == 5


def test_verified_lock_detail_suffices_when_list_name_was_missed(tmp_path):
    ledger = Ledger(tmp_path, "123456789", SWARM)
    ledger.observe(overview(("欢愉", 1209, 779), ("6", 1159, 778)))
    assert ledger.record_requirement(detail(), "欢愉I")
    assert ledger.chapter_targets() == [(2, 2, "欢愉I", 6, 8)]
    ledger.observe(listing(("收集章节「欢愉I」", 518, 493), ("已领取", 1418, 496)))
    ledger.record_requirement(detail(), "欢愉I")
    assert not ledger.chapter_targets()


@pytest.mark.parametrize("changed", [True, False])
def test_changed_requirement_needs_two_matching_reads(tmp_path, monkeypatch, changed):
    ledger = Ledger(tmp_path, "123456789", SWARM)
    chart = star_map()
    frames = iter([chart, detail(number=9), detail(number=7 if changed else 9), chart])
    monkeypatch.setattr(rewards, "observe", lambda: next(frames))
    monkeypatch.setattr(rewards, "sleep", lambda _: None)
    monkeypatch.setattr(rewards, "click", lambda *args: True)
    rewards._inspect_locks(chart, ledger, set())
    assert ledger.data["chapter_requirements"] == ({} if changed else {"欢愉I": [9, 2]})


def test_lock_disappears_or_changes_account_no_click(tmp_path, monkeypatch):
    ledger = Ledger(tmp_path, "123456789", SWARM)
    unlocked = star_map(locked=False)
    monkeypatch.setattr(rewards, "click", lambda *xy: pytest.fail("不应点击"))
    monkeypatch.setattr(rewards, "observe", lambda: unlocked)
    assert rewards._inspect_locks(star_map(), ledger, set()) == unlocked
    unlocked.labels += (Label("UID:223456789", (96, 1050)),)
    with pytest.raises(rewards.Intervention, match="UID"):
        rewards._inspect_locks(star_map(), ledger, set())


def test_top_node_is_selected_below_the_header(tmp_path, monkeypatch):
    screen = view((SWARM, 146, 52), ("勤见行迹", 154, 80), ("行者之道", 170, 273),
                  ("点亮「行者之道」", 961, 196), ("化身闪鳞之彩", 784, 353), ("进行中", 786, 395))
    monkeypatch.setattr(rewards, "observe", lambda: screen)
    monkeypatch.setattr(rewards, "sleep", lambda _: None)
    click = Mock()
    monkeypatch.setattr(rewards, "click", click)
    rewards._trail(screen, Ledger(tmp_path, "123456789", SWARM))
    click.assert_called_once_with(784, 293)


def test_trail_reads_additional_visible_branch(tmp_path, monkeypatch):
    ledger = Ledger(tmp_path, "123456789", SWARM)

    def tree(*labels):
        return view((SWARM, 146, 52), ("勤见行迹", 154, 80), ("行者之道", 170, 273),
                    ("点亮「行者之道」", 961, 196), *labels)

    first = tree(("扑满大量争夺战", 617, 538), ("进行中", 617, 580),
                 ("双重位面转换器", 958, 954), ("已完成", 958, 996))
    second = tree(("忆泡泄露大灾变", 958, 538), ("进行中", 958, 580))
    frames = iter([first, first, second, second, second])
    clicks = []
    monkeypatch.setattr(rewards, "observe", lambda: next(frames))
    monkeypatch.setattr(rewards, "click", lambda *xy: clicks.append(xy))
    monkeypatch.setattr(rewards, "sleep", lambda _: None)
    monkeypatch.setattr(rewards, "drag", lambda *args: True)
    rewards._trail(first, ledger)
    assert clicks == [(617, 408), (958, 408)]
    assert ledger.data["nodes"]["忆泡泄露大灾变"] == "进行中"
