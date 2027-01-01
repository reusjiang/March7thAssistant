"""用构造的 OCR 帧测试扩展任务的入口、推进和停止条件，不接触游戏窗口。"""

import sys
from types import SimpleNamespace
from unittest.mock import Mock, call

import pytest
from PIL import Image

from module.accounts import runtime
from tasks.weekly.unknowable_ui import Frame, Label
from tools import expansion
from tools.expansion import actions, flow
from tools.expansion.actions import Intervention
from tools.expansion.goals import GOLD, SWARM, Ledger
from utils import tasks


def frame(*labels, battle=False):
    view = Frame(Image.new("RGB", (1920, 1080)), [Label(text, (x, y)) for text, x, y in labels])
    view.battle = battle
    return view


def home(mode=GOLD):
    return frame((mode, 164, 80), ("开始探索", 958, 812), ("玩法奖励", 128, 993))


@pytest.fixture
def ui(monkeypatch):
    inputs = Mock()
    for name in ("click", "drag", "key", "observe", "check", "sleep"):
        monkeypatch.setattr(flow, name, getattr(inputs, name))
    monkeypatch.setattr("module.screen.screen.change_to", inputs.navigate)
    monkeypatch.setattr(actions, "auto", inputs.auto)
    monkeypatch.setattr(flow.rewards, "audit", inputs.audit)
    inputs.audit.side_effect = lambda view, *args: view
    return inputs


@pytest.fixture
def ledger(tmp_path):
    return Ledger(tmp_path, "123456789", GOLD)


@pytest.mark.parametrize("task,mode", [("goldgears", GOLD), ("swarm", SWARM)])
def test_cli_restricts_takeover_to_local_windows_pc(monkeypatch, task, mode):
    assert mode in tasks.CLI_ONLY_TASKS[task]
    assert task in runtime.TAKEOVER and task in tasks.PAUSABLE_TASKS
    config = SimpleNamespace(control_backend="local", ui_profile="pc_1080")
    monkeypatch.setattr(sys, "platform", "linux")
    assert not tasks.task_is_supported(task, config)
    monkeypatch.setattr(sys, "platform", "win32")
    assert tasks.task_is_supported(task, config)
    config.ui_profile = "touch_720"
    assert not tasks.task_is_supported(task, config)
    config.ui_profile = "pc_1080"
    for backend in ("cloud", "adb", "playcover"):
        config.control_backend = backend
        assert not tasks.task_is_supported(task, config)


@pytest.mark.parametrize("account", [None, {"uid": "987654321"}])
def test_run_refuses_missing_or_mismatched_account(monkeypatch, account):
    session = Mock(record={"account": account})
    start = Mock()
    monkeypatch.setattr("tasks.game.start", start)
    monkeypatch.setattr("module.config.cfg", SimpleNamespace(bound_account="123456789"))
    assert expansion.run(GOLD, session) is False
    start.assert_not_called()
    assert session.note.call_args.kwargs["error"]


def test_intervention_preserves_reason_and_never_reports_success(monkeypatch, tmp_path):
    session = Mock(record={"account": {"uid": "123456789"}})
    cfg = SimpleNamespace(bound_account="123456789")
    monkeypatch.setattr("tasks.game.start", Mock())
    monkeypatch.setattr("module.config.cfg", cfg)
    verify = Mock()
    monkeypatch.setattr(runtime, "verify_ready", verify)
    monkeypatch.setattr("utils.paths.data_dir", lambda: tmp_path)
    monkeypatch.setattr(actions, "start_timer", Mock())
    monkeypatch.setattr(flow, "explore", Mock(side_effect=Intervention("请检查目标难度")))
    assert expansion.run(SWARM, session) is False
    verify.assert_called_once_with(cfg)
    assert "请检查目标难度" in session.note.call_args.kwargs["error"]


def test_deadline_is_checked_before_input(monkeypatch, ui, ledger):
    clock = Mock()
    clock.monotonic.return_value = 20
    monkeypatch.setattr(actions, "time", clock)
    monkeypatch.setattr(actions, "pause_ctl", Mock())
    monkeypatch.setattr(actions, "_deadline", 0)
    monkeypatch.setattr(actions, "_ledger", None)
    actions.start_timer(60, ledger)
    clock.monotonic.return_value = 81
    with pytest.raises(Intervention):
        actions.key("esc")
    ui.auto.press_key.assert_not_called()


def test_nested_capture_detects_changed_uid(monkeypatch, ui, ledger):
    monkeypatch.setattr(actions, "_ledger", ledger)
    monkeypatch.setattr(actions, "check", Mock())
    monkeypatch.setattr(Frame, "read", Mock(return_value=frame(("UID:987654321", 98, 1053))))
    with pytest.raises(Intervention, match="UID|账号"):
        actions.observe()
    Frame.read.assert_called_once()


def test_swarm_uid_conflict_requires_two_visible_matches_and_returns_latest_frame(monkeypatch, ui, tmp_path):
    monkeypatch.setattr(actions, "_ledger", Ledger(tmp_path, "123456789", SWARM))
    monkeypatch.setattr(actions, "check", Mock())
    monkeypatch.setattr(actions, "sleep", ui.sleep)
    current = frame(("UID:123456789", 98, 1053), ("选择祝福", 140, 80))
    monkeypatch.setattr(Frame, "read", Mock(side_effect=[
        frame(("UID:123456788", 98, 1053), battle=True),
        frame(("UID：123456789", 98, 1053), battle=True), current]))
    assert actions.observe() is current
    assert ui.auto.take_screenshot.call_count == 3
    ui.auto.press_key.assert_not_called()
    ui.auto.click_element_with_pos.assert_not_called()


@pytest.mark.parametrize("first,second,reads", [
    ((), (), 2),
    (("UID:987654321",), (), 2),
    (("UID:123456789",), (), 3),
    (("UID:123456789",), ("UID:987654321",), 3),
    (("UID:123456789",), ("UID:123456789", "UID:987654321"), 3),
])
def test_swarm_uid_recheck_stops_on_missing_or_conflicting_evidence(
        monkeypatch, ui, tmp_path, first, second, reads):
    monkeypatch.setattr(actions, "_ledger", Ledger(tmp_path, "123456789", SWARM))
    monkeypatch.setattr(actions, "check", Mock())
    monkeypatch.setattr(actions, "sleep", ui.sleep)
    views = [frame(*((s, 98, 1053) for s in names)) for names in (("UID:987654321",), first, second)]
    monkeypatch.setattr(Frame, "read", Mock(side_effect=views))
    with pytest.raises(Intervention, match="UID"):
        actions.observe()
    assert ui.auto.take_screenshot.call_count == reads
    ui.auto.press_key.assert_not_called()
    ui.auto.click_element_with_pos.assert_not_called()


@pytest.mark.parametrize("warning", [
    "是否覆盖当前存档？", "是否放弃当前探索？", "消耗星琼", "消耗开拓力", "使用沉浸器", "使用燃料",
])
def test_resource_and_save_prompts_take_priority_over_buttons(ui, ledger, warning):
    ui.observe.return_value = frame((GOLD, 150, 52), (warning, 960, 475), ("点击空白处关闭", 960, 900))
    with pytest.raises(Intervention):
        flow.explore(GOLD, ledger)
    ui.click.assert_not_called()
    ui.key.assert_not_called()
    ui.navigate.assert_not_called()


@pytest.mark.parametrize("other", [SWARM, "不可知域", "差分宇宙"])
def test_other_mode_is_preserved_even_on_home(ui, ledger, other):
    ui.observe.return_value = home(other)
    with pytest.raises(Intervention):
        flow.explore(GOLD, ledger)
    ui.audit.assert_not_called()
    ui.navigate.assert_not_called()
    ui.click.assert_not_called()


def test_no_new_run_when_all_rewards_confirmed_after_audit(ui, ledger, monkeypatch):
    ui.observe.return_value = home()
    monkeypatch.setattr(ledger, "complete", lambda: ui.audit.called)
    assert flow.explore(GOLD, ledger) is True
    ui.audit.assert_called_once()
    ui.click.assert_not_called()


@pytest.mark.parametrize("mode", [GOLD, SWARM])
def test_unconfirmed_receipts_stop_at_home_after_audit(ui, tmp_path, mode):
    book = Ledger(tmp_path, "123456789", mode)
    book.data["counts"].update(首通=[5, 5, False], 章节=[13, 13, False], 秘闻=[28, 28, False],
                                测试=[12, 12, False], 初级难题=[6, 12, False])
    ui.observe.return_value = home(mode)
    with pytest.raises(Intervention, match="星琼"):
        flow.explore(mode, book)
    ui.audit.assert_called_once()
    ui.click.assert_not_called()
    assert not book.complete()


def test_last_swarm_clear_read_on_difficulty_page_does_not_start_run(ui, tmp_path):
    book = Ledger(tmp_path, "123456789", SWARM)
    for level in range(1, 5):
        book._record_first(level, True)
    ui.observe.return_value = frame((SWARM, 153, 80), ("难度Ⅴ", 1366, 120), ("首次通关奖励", 1270, 254),
                                    ("已领取", 1270, 400), ("下载初始角色", 1541, 962))
    with pytest.raises(Intervention, match="星琼"):
        flow.explore(SWARM, book)
    assert book._claimed("首通")
    ui.click.assert_not_called()


def test_stalled_home_never_repeats_audit_or_start(ui, ledger):
    ui.observe.return_value = home()
    with pytest.raises(Intervention):
        flow.explore(GOLD, ledger)
    ui.audit.assert_called_once()
    ui.click.assert_called_once_with(958, 812)
    assert ledger.data["runs"] == 0


def test_wrong_uid_after_start_stops_before_next_input(ui, ledger):
    ui.observe.side_effect = [home(), frame((GOLD, 164, 80), ("UID:987654321", 98, 1053),
                                            ("下载初始角色", 1541, 950), ("难度I", 1522, 132))]
    with pytest.raises(Intervention, match="UID|账号"):
        flow.explore(GOLD, ledger)
    ui.click.assert_called_once_with(958, 812)


@pytest.mark.parametrize("result,wins", [("探索成功", 1), ("探索失败", 0)])
def test_settlement_only_counts_one_run_and_rechecks_rewards(ui, ledger, monkeypatch, result, wins):
    settlement = frame((GOLD, 153, 51), (result, 960, 125), ("点击空白处关闭", 960, 890))
    ui.observe.side_effect = [settlement, settlement, home()]
    monkeypatch.setattr(ledger, "complete", lambda: ui.audit.called)
    assert flow.explore(GOLD, ledger) is True
    assert (ledger.data["runs"], ledger.data["wins"]) == (1, wins)
    ui.audit.assert_called_once()


def test_nihility_report_counts_one_attempt_and_rechecks_chapters(ui, ledger, monkeypatch):
    swarm = Ledger(ledger.file.parent.parent, ledger.uid, SWARM)
    report = frame(("来自黑塔的分析报告", 866, 236), ("探索中断", 433, 550),
                   (SWARM, 433, 621), ("点击空白处继续", 962, 912))
    assert not flow._swarm_interrupted(frame(("探索中断", 433, 550), (SWARM, 433, 621)))
    ui.observe.side_effect = [report, report, home(SWARM)]
    monkeypatch.setattr(swarm, "complete", lambda: ui.audit.called)
    monkeypatch.setattr(flow.rooms, "click", ui.click)
    assert flow.explore(SWARM, swarm)
    assert (swarm.data["runs"], swarm.data["wins"]) == (1, 0)
    assert not swarm.data["chapters"] and not swarm.data["swarm_path_wins"]
    ui.audit.assert_called_once()


def test_unknown_screen_stops_without_new_inputs_or_win(ui, ledger, monkeypatch):
    ui.observe.return_value = frame((GOLD, 153, 51))
    monkeypatch.setattr(flow, "step", Mock(return_value=False))
    with pytest.raises(Intervention):
        flow.explore(GOLD, ledger)
    assert 1 < ui.observe.call_count < 40
    assert not ledger.complete() and ledger.data["runs"] == 0
    ui.click.assert_not_called()
    ui.key.assert_not_called()


def test_swarm_loading_icon_can_outlast_unknown_screen_budget(ui, ledger, monkeypatch):
    swarm = Ledger(ledger.file.parent.parent, ledger.uid, SWARM)
    loading = frame(("品", 962, 548), ("UID:123456789", 90, 1053))
    loading.image.paste((219, 194, 145), (940, 520, 980, 560))
    monkeypatch.setattr(flow, "_resume", lambda *args: loading)
    monkeypatch.setattr(swarm, "complete", lambda: ui.audit.called)
    ui.observe.side_effect = [loading] * 14 + [home(SWARM)]
    assert flow.explore(SWARM, swarm)
    assert ui.observe.call_count == 15
    ui.click.assert_not_called()
    ui.key.assert_not_called()

    ui.observe.side_effect = None
    ui.observe.return_value = loading
    with pytest.raises(Intervention, match="加载超时"):
        flow.explore(SWARM, swarm)
    assert ui.observe.call_count == 15 + 35
    ui.click.assert_not_called()


def test_swarm_loading_distinguishes_empty_frames_and_dialogs():
    assert not flow._swarm_loading(frame(("品", 963, 540)))
    assert flow._swarm_loading(frame(("新位面写入中", 960, 880)))
    dialog = frame(("取消", 730, 675), ("确认", 1180, 675))
    dialog.image.paste("white", (940, 520, 980, 560))
    assert not flow._swarm_loading(dialog)


def test_failed_transition_from_expansion_device_does_not_click_again(ui):
    device = frame(("扩展装置", 150, 52), (SWARM, 930, 565), (GOLD, 930, 800))
    ui.observe.return_value = device
    with pytest.raises(Intervention):
        flow.enter(device, SWARM)
    assert ui.click.call_count == 1
    ui.drag.assert_not_called()


def test_expansion_device_waits_until_requested_title_is_visible(ui):
    device = frame(("扩展装置", 150, 52), (GOLD, 930, 565), (SWARM, 930, 800))
    target = home()
    ui.observe.side_effect = [device, frame(), target]
    assert flow.enter(device, GOLD) is target
    assert ui.click.call_count == 1
    ui.drag.assert_not_called()


def test_difficulty_selection_precedes_download(ui):
    goal = {"difficulty": 3}
    current = frame((GOLD, 164, 80), ("难度IV", 1522, 132), ("IV", 126, 502), ("下载初始角色", 1541, 950))
    chosen = frame((GOLD, 164, 80), ("难度Ⅲ", 1522, 132), ("Ⅲ", 126, 394), ("下载初始角色", 1541, 950))
    assert flow.setup(current, GOLD, goal)
    ui.click.assert_called_once_with(126, 394)
    assert flow.setup(chosen, GOLD, goal)
    ui.click.assert_called_with(1541, 950)


@pytest.mark.parametrize("area", ["战斗", "·精英"])
def test_swarm_reenter_uses_active_save_only(ui, tmp_path, monkeypatch, area):
    book = Ledger(tmp_path, "123456789", SWARM)
    room = frame((area, 80, 28), ("状态效果", 1816, 244))
    menu = frame(("模拟宇宙：寰宇蝗灾", 1520, 67), ("难度Ⅳ", 1516, 108), ("探索进度", 1520, 594),
                 ("暂离", 1360, 812), ("结束并结算", 1402, 956))
    office = frame(("黑塔的办公室", 120, 30), ("「模拟宇宙」", 1300, 620))
    device = frame(("扩展装置", 151, 66), ("进行中", 847, 524), (SWARM, 878, 560))
    saved = frame((SWARM, 153, 80), ("结束并结算", 1300, 959), ("继续进度", 1670, 960))
    monkeypatch.setattr(flow, "selected_expansion", lambda f: SWARM)
    monkeypatch.setattr(flow, "enter", Mock(return_value=saved))
    ui.observe.side_effect = [room, menu, office, device, room]
    assert flow._reenter_swarm(book) is room
    assert ui.key.call_args_list == [call("esc"), call("f")]
    assert ui.click.call_args_list == [call(1360, 812), call(1670, 960)]
    assert book.data["runs"] == 0
    ui.click.reset_mock()
    ui.observe.side_effect = [room, menu, office, device]
    monkeypatch.setattr(flow, "selected_expansion", lambda f: GOLD)
    with pytest.raises(Intervention, match="存档"):
        flow._reenter_swarm(book)
    ui.click.assert_called_once_with(1360, 812)


@pytest.mark.parametrize("area", ["战斗", "·精英", "·事件·虫群", "战斗·虫群", "首领", "空白", "·奖励"])
def test_swarm_only_retries_exit_once_per_room(ui, tmp_path, monkeypatch, area):
    book = Ledger(tmp_path, "123456789", SWARM)
    room = frame((area, 80, 28), ("状态效果", 1816, 244))
    monkeypatch.setattr(flow, "_resume", Mock(return_value=room))
    retry = Mock(return_value=room)
    monkeypatch.setattr(flow, "_reenter_swarm", retry)
    monkeypatch.setattr(flow, "step", Mock(side_effect=flow.rooms.ExitBlocked("出口受阻")))
    with pytest.raises(Intervention, match="出口受阻"):
        flow.explore(SWARM, book)
    retry.assert_called_once_with(book)


def test_swarm_entrance_stops_on_enemy_or_interaction(ui, monkeypatch, tmp_path):
    book = Ledger(tmp_path, "123456789", SWARM)
    book.party = ("一", "二", "三", "四")
    first = frame(("战斗", 80, 28), ("状态效果", 1816, 244))
    near = frame(("战斗", 80, 28), ("状态效果", 1816, 244))
    near.interaction_ready = True
    ui.observe.return_value = near
    monkeypatch.setattr(flow, "_party_matches", Mock(return_value=True))
    monkeypatch.setattr(flow.rooms, "hold", ui.move)
    direction = Mock(return_value=None)
    monkeypatch.setattr(flow.rooms, "_enemy_direction", direction)
    assert flow._advance_from_entrance(first, book) is near
    ui.move.assert_called_once_with("w", 2.6)
    direction.return_value = (4, 1)
    assert flow._advance_from_entrance(first, book) is first
    assert ui.move.call_count == 1


def test_swarm_entrance_crate_corner_stops_at_device(ui, monkeypatch, tmp_path):
    book = Ledger(tmp_path, "123456789", SWARM)
    book.party = ("一", "二", "三", "四")
    room = frame(("战斗", 80, 28), ("状态效果", 1816, 244))
    assert not flow.rooms._crate_corner(Frame(room.image.copy(), room.labels))
    room.image.paste("lime", (1180, 290, 1290, 430))
    assert not flow.rooms._crate_corner(Frame(room.image.copy(), room.labels))
    room.image.paste((133, 104, 87), (100, 470, 590, 700))
    room.image.paste((47, 72, 100), (740, 135, 1030, 350))
    assert flow.rooms._crate_corner(room)
    device = frame(("战斗", 80, 28), ("状态效果", 1816, 244), ("觐见装置", 780, 337))
    ui.observe.side_effect = [room] * 5 + [device]
    monkeypatch.setattr(flow, "_party_matches", Mock(return_value=True))
    monkeypatch.setattr(flow.rooms, "hold", ui.move)
    assert flow._advance_from_entrance(room, book) is device
    assert ui.move.call_args_list == [call("w", 2.6), call("w", 2.1), call("w", 1.3),
                                     call("s", 1.58), call("d", 3.35), call("d", 2.7)]


def test_swarm_checks_selected_difficulty_even_when_left_labels_unreadable(ui):
    view = frame((SWARM, 153, 80), ("模拟宇宙：寰宇蝗灾难度Ⅲ", 1366, 120),
                 ("首次通关奖励", 1270, 254), ("通关可获得积分13000", 1324, 164),
                 ("下载初始角色", 1541, 962))
    goal = {"difficulty": 4}
    assert flow.setup(view, SWARM, goal)
    with pytest.raises(Intervention, match="难度"):
        flow.setup(view, SWARM, goal)
    ui.click.assert_called_once_with(127, 502)


def test_red_difficulty_v_uses_two_visible_anchors(ui):
    view = frame((GOLD, 164, 80), ("难度V", 1521, 132), ("Ⅲ", 126, 396),
                 ("IV", 126, 503), ("下载初始角色", 1541, 950))
    assert flow.setup(view, GOLD, {"difficulty": 1})
    ui.click.assert_called_once_with(126, 180)


def test_initial_party_requires_all_four_occupied_slots(ui):
    labels = [(SWARM, 144, 52), ("下载初始角色", 178, 80), ("下载角色", 664, 761),
              ("启动「模拟宇宙」", 1618, 983)]
    for size in (0, 3, 4):
        view = frame(*labels)
        for x in (669, 775, 880, 986)[:size]:
            view.image.paste("orange", (x-15, 820, x+15, 850))
        if size == 4:
            assert flow.setup(view, SWARM, {})
        else:
            with pytest.raises(Intervention, match="四人"):
                flow.setup(view, SWARM, {})
    ui.click.assert_called_once_with(1618, 983)


@pytest.mark.parametrize("die,group", [("投资出售", 2), ("数据膨胀", 3)])
def test_dice_tab_matches_test_group(ui, die, group):
    assembly = frame((GOLD, 153, 52), ("骰面装配", 153, 80), ("事件推演", 908, 154))
    assert flow.setup(assembly, GOLD, {"die": die})
    ui.click.assert_called_once_with(255 + 126 * group, 152)


def test_unavailable_advanced_die_does_not_fall_back_to_equipped_die(ui):
    assembly = frame((GOLD, 153, 52), ("骰面装配", 153, 80), ("事件推演", 908, 154),
                     ("战斗推演", 630, 530), ("未解锁", 647, 609), ("确认", 1674, 974))
    goal = {"die": "战斗推演", "challenge": 10}
    with pytest.raises(Intervention):
        for _ in range(4):
            flow.setup(assembly, GOLD, goal)
    assert call(1674, 974) not in ui.click.call_args_list
    assert call(630, 530) not in ui.click.call_args_list


def test_path_selection_and_confirmation_are_separate_steps(ui):
    goal = {"path": "巡猎"}
    paths = frame(("命途", 130, 80), ("请选择想要踏上的命途", 961, 138), ("存护", 164, 703), ("巡猎", 848, 703))
    details = frame(("命途", 130, 80), ("命途强化", 424, 164), ("巡猎", 246, 705), ("确认", 1689, 974))
    assert flow.setup(paths, SWARM, goal)
    assert flow.setup(details, SWARM, goal)
    assert ui.click.call_args_list == [call(848, 703), call(1689, 974)]


def test_swarm_path_must_match_both_labels(ui):
    details = frame((SWARM, 144, 52), ("命途", 129, 80), ("命途回响", 655, 144),
                    ("毁灭", 518, 245), ("骰面效果", 487, 490), ("毁灭", 261, 847), ("确认命途", 1579, 986))
    assert not flow.setup(details, SWARM, {"path": "巡猎"})
    assert flow.setup(details, SWARM, {"path": "毁灭"})
    ui.click.assert_called_once_with(1579, 986)


def test_account_party_is_shared_by_modes_but_not_by_accounts(ui, ledger):
    ledger.file.parent.mkdir(parents=True, exist_ok=True)
    ledger.file.with_name("party.json").write_text('["爻光","绯英","真珠","星神★阿哈"]', encoding="utf-8")
    root = ledger.file.parent.parent
    party = Ledger(root, ledger.uid, SWARM).party
    assert party == Ledger(root, ledger.uid, GOLD).party
    assert not Ledger(root, "987654321", SWARM).party
    assert flow._party_matches(frame(("绯英", 1754, 321), ("爻光", 1754, 414),
                                     ("真珠", 1754, 508), ("星神★阿哈", 1725, 601)), party)


def test_swarm_enters_from_overworld_without_requiring_party_outside(ui, ledger, monkeypatch):
    swarm = Ledger(ledger.file.parent.parent, ledger.uid, SWARM)
    swarm.party = ("爻光", "绯英", "真珠", "星神★阿哈")
    outside = frame(("流梦礁", 85, 28), ("状态效果", 1815, 244), ("艾莲", 1754, 414))
    with Image.open("./assets/images/screen/main.png") as phone:
        outside.image.paste(phone.convert("RGB"), (27, 66))
    ui.observe.return_value = outside
    destination = home(SWARM)
    enter = Mock(return_value=destination)
    monkeypatch.setattr(flow, "enter", enter)
    assert flow._resume(SWARM, swarm) is destination
    enter.assert_called_once_with(outside, SWARM, swarm)
    ui.key.assert_not_called()

    # 同样的状态栏，缺少手机入口时不得把局内错误队伍当作大世界。
    ui.observe.return_value = frame(("战斗", 85, 28), ("状态效果", 1815, 244), ("艾莲", 1754, 414))
    with pytest.raises(Intervention, match="指定的四人"):
        flow._resume(SWARM, swarm)
    assert enter.call_count == 1
    ui.key.assert_not_called()


def test_wrong_team_stops_before_field_input_and_never_starts_unknown_portraits(ui, ledger):
    ledger.party = ("爻光", "绯英", "真珠", "星神★阿哈")
    ui.observe.return_value = frame(("战斗", 80, 28), ("状态效果", 1810, 244),
                                    ("绯英", 1754, 321), ("爻光", 1754, 414),
                                    ("丹恒·腾荒", 1727, 508), ("那刻夏", 1742, 601))
    with pytest.raises(Intervention, match="指定的四人"):
        flow.explore(GOLD, ledger)
    ui.observe.return_value = frame((GOLD, 144, 52), ("下载初始角色", 178, 80),
                                    ("下载角色", 664, 761), ("启动「模拟宇宙」", 1618, 983))
    with pytest.raises(Intervention, match="已指定队伍"):
        flow.explore(GOLD, ledger)
    ui.click.assert_not_called()
    ui.key.assert_not_called()
    ui.navigate.assert_not_called()


def test_dialogue_with_ocr_noise_and_false_battle_marker_still_stops():
    watchdog = flow.Watchdog()
    with pytest.raises(Intervention, match="重复|反复"):
        for i in range(30):
            text = "老客户接下来我要教会你贸易的最后一条准" + chr(0x4e00+i)
            watchdog.inspect(frame((GOLD, 153, 51), ("事件", 128, 80), (text, 1576, 622+i % 3),
                                   (f"{i}ms", 1846, 95), battle=True))


def _boss_field(x=None, y=None):
    labels = [("首领", 82, 28), ("状态效果", 1811, 244)]
    if x is not None:
        labels.append(("勤见装置", x, y))
    return frame(*labels)


def test_swarm_watchdog_allows_bounded_progress_near_exit():
    watchdog = flow.Watchdog(SWARM)
    field = _boss_field()
    for _ in range(29):
        watchdog.inspect(field)
    # 实机在第 33 帧已经接近出口。不能在继续靠近时立即暂离重进。
    for x, y in [(996, 328), (1000, 327), (1006, 323), (1016, 318)]:
        watchdog.inspect(_boss_field(x, y))
    for y in range(315, 300, -3):
        watchdog.inspect(_boss_field(998, y))
    with pytest.raises(flow.rooms.ExitBlocked):
        watchdog.inspect(_boss_field(998, 300))


@pytest.mark.parametrize("mode,x,ys", [
    (GOLD, 1000, [328, 327, 323, 318]),
    (SWARM, 1000, [328, 328, 328, 328]),
    (SWARM, 1000, [328, 327, 325, 324]),
    (SWARM, 1000, [328, 324, 325, 318]),
    (SWARM, 1000, [328, None, 323, 318]),
    (SWARM, 1300, [328, 327, 323, 318]),
])
def test_watchdog_keeps_limit_without_progress_toward_swarm_exit(mode, x, ys):
    watchdog = flow.Watchdog(mode)
    field = _boss_field()
    for _ in range(29):
        watchdog.inspect(field)
    for y in ys[:-1]:
        watchdog.inspect(_boss_field(x, y) if y else field)
    with pytest.raises(flow.rooms.ExitBlocked):
        watchdog.inspect(_boss_field(x, ys[-1]))


def test_battle_has_independent_deadline(monkeypatch):
    clock = Mock()
    monkeypatch.setattr(flow, "time", clock)
    watchdog = flow.Watchdog()
    battle = frame(("自动战斗", 1660, 57), battle=True)
    for second in range(1, 50):
        clock.monotonic.return_value = second
        watchdog.inspect(battle)
    clock.monotonic.return_value = 602
    with pytest.raises(Intervention, match="战斗"):
        watchdog.inspect(battle)


def test_resume_only_matching_mode_current_save(ui, ledger):
    view = frame((GOLD, 164, 80), ("探索进度：第二位面", 1705, 900),
                 ("结束并结算", 1352, 950), ("继续进度", 1706, 950))
    assert flow.setup(view, GOLD, {})
    ui.click.assert_called_once_with(1706, 950)
    assert not flow.setup(view, SWARM, {})
    prompt = frame(("当前有正在进行中的存档，无法进入新关卡", 960, 532),
                   ("快捷结束并结算", 770, 720), ("确认", 1188, 720))
    with pytest.raises(Intervention, match="已保留进度"):
        flow._guard(prompt, SWARM, ledger)
    assert ui.click.call_count == 1


def test_checkpoint_requires_matching_labels_account_and_freshness(ui, ledger, monkeypatch):
    labels = [("首领区域", 860, 144), ("虚卒·践踏者（错误）", 1210, 239),
              ("首领获得物理属性弱点", 1422, 325), ("外宇宙之炎（错误）", 1204, 562),
              ("请选择首领", 1687, 979)]
    ledger.checkpoint(frame(*labels))
    assert ledger.resume_matches(frame(*[(v.replace("（", "("), x, y) for v, x, y in labels]))
    assert not ledger.resume_matches(frame(*labels, ("UID:987654321", 98, 1053)))
    assert not ledger.resume_matches(frame(*labels[:2]))
    ledger.data["checkpoint"]["at"] -= 1900
    assert not ledger.resume_matches(frame(*labels))


def test_difficulty_must_change_before_download(ui):
    view = frame((GOLD, 164, 80), ("难度IV", 1522, 132), ("IV", 126, 502), ("下载初始角色", 1541, 950))
    with pytest.raises(Intervention, match="难度"):
        flow.setup(view, GOLD, {"difficulty": 3, "tried_difficulty": True})
    ui.click.assert_not_called()


def empty_target_prompt(message="是否放弃本次骰面效果选择，并获取10宇宙碎片？"):
    return frame(("提示", 960, 414), (message, 954, 526), ("取消", 769, 671), ("确认", 1188, 671))


def test_swarm_resume_rechecks_memory_copy_before_skipping_empty_effect(ui, tmp_path):
    ledger = Ledger(tmp_path, "123456789", SWARM)
    prompt = empty_target_prompt("是否放弃本次般面效果选择，并获取10宇宙碎片？")
    board = frame(("选择生效目标", 884, 144), ("扰动等级", 484, 174), ("生效中", 653, 516),
                  ("【记忆?与质欲】", 653, 462), ("选择1个区域，将该区域复制", 653, 558),
                  ("首领区域除外", 653, 625), ("没有符合条件的目标", 1630, 905),
                  ("放弃", 1647, 984), ("+10", 1812, 984))
    ui.observe.side_effect = [prompt, board]
    assert flow._resume(SWARM, ledger) is board
    ui.click.assert_called_once_with(769, 671)
    with pytest.raises(Intervention):
        flow._guard(prompt, SWARM, ledger)


def test_empty_effect_only_confirms_after_verifying_board(ui, ledger, monkeypatch):
    board = frame(("选择生效目标", 884, 144), ("倒计时", 484, 174), ("生效中", 653, 516),
                  ("没有符合条件的目标", 1630, 905), ("放弃", 1647, 984), ("+10", 1812, 984))
    ledger.checkpoint(board)
    monkeypatch.setattr(flow.board, "click", ui.click)
    monkeypatch.setattr(ledger, "complete", lambda: ui.audit.called)
    ui.observe.side_effect = [empty_target_prompt(), board, empty_target_prompt(), home()]
    assert flow.explore(GOLD, ledger)
    assert ui.click.call_args_list == [call(769, 671), call(1647, 984), call(1188, 671)]


@pytest.mark.parametrize("message", [
    "是否放弃本次骰面效果选择，并消耗10宇宙碎片？", "是否放弃本次探索，并获取10宇宙碎片？",
    "是否放弃本次骰面效果选择，并获取10宇宙碎片？消耗星琼",
])
def test_dice_prompt_requires_full_match(ui, ledger, message):
    ui.observe.return_value = empty_target_prompt(message)
    with pytest.raises(Intervention):
        flow.explore(GOLD, ledger)
    ui.click.assert_not_called()


def test_pot_intro_allows_partial_room_title_but_not_confirmation():
    labels = [("险", 92, 28), ("敲罐子挑战", 853, 416), ("目标1：击破数量15个", 951, 534),
              ("点击空白处关闭", 964, 802)]
    assert flow._pot_challenge(frame(*labels))
    assert not flow._pot_challenge(frame(*labels, ("确认", 1210, 668)))
    assert not flow._pot_challenge(frame(*labels[1:]))


@pytest.mark.parametrize("weakness", ["弱点", "等级87弱点", "等级95弱点", "等级95弱点@"])
def test_final_boss_intro_identifies_gold_without_title(ui, ledger, weakness):
    labels = [("首领", 82, 28), ("弱化效果", 780, 318), ("回响推演：毁灭", 801, 503),
              ("在第三位面【首领】区域挑战首领的战斗中，首领获得物理属性弱点。", 1062, 358),
              (weakness, 832, 732), ("确认", 1390, 729)]
    intro = frame(*labels)
    ui.observe.return_value = intro
    assert flow._resume(GOLD, ledger) is intro
    assert not flow._final_boss_info(intro, SWARM)
    assert not flow._final_boss_info(frame(*labels, ("取消", 734, 729)), GOLD)
    assert not flow._final_boss_info(frame(*labels[1:]), GOLD)
    for text, x in (("弱点击破", 832), ("等级95弱点效果", 832), ("等级95弱点@@", 832), (weakness, 1170)):
        assert not flow._final_boss_info(frame(*labels[:4], (text, x, 732), labels[-1]), GOLD)
    assert flow.step(intro, GOLD, {})
    ui.click.assert_called_once_with(1390, 729)
    ui.navigate.assert_not_called()


@pytest.mark.parametrize("title", ["首领·虫群", "虫群·首领"])
def test_swarm_boss_intro_requires_both_plane_effects_and_matching_mode(ui, title):
    labels = [(title, 107, 28), ("击败第一位面首领时获得", 1321, 318),
              ("击败第二位面首领时获得", 1321, 506), ("虫群·真蛰虫（完整）", 520, 736), ("确认", 1390, 729)]
    intro = frame(*labels)
    assert not flow._final_boss_info(intro, GOLD)
    for i in range(len(labels)):
        assert not flow._final_boss_info(frame(*labels[:i], *labels[i+1:]), SWARM)
    for warning in ("取消", "购买", "放弃", "结束并结算", "消耗开拓力"):
        assert not flow._final_boss_info(frame(*labels, (warning, 810, 705)), SWARM)
    assert flow.step(intro, SWARM, {})
    ui.click.assert_called_once_with(1390, 729)
