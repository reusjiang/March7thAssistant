"""扩展装置区域操作的离线测试，不连接游戏。"""

from unittest.mock import Mock, call

import pytest
from PIL import Image, ImageDraw

from tasks.weekly import unknowable_ui as ui
from tools.expansion import rooms


def make(*labels):
    frame = ui.Frame(Image.new("RGB", (1920, 1080)), [ui.Label(s, (x, y)) for s, x, y in labels])
    frame.battle = False
    return frame


@pytest.fixture
def inputs(monkeypatch):
    inputs = Mock()
    monkeypatch.setattr(rooms.turn_mode, "can_turn", lambda: True)
    for name in ("attack", "hold", "key", "click", "observe", "sleep", "turn", "turn_left"):
        monkeypatch.setattr(rooms, name, getattr(inputs, name))
    monkeypatch.setattr(rooms, "_hotkey", lambda _, default: default)
    monkeypatch.setattr(ui, "portal_targets", lambda *args, **kwargs: ())
    return inputs


@pytest.mark.parametrize("title", ["选择祝福", "选择奇物"])
def test_prioritizes_uncollected_even_over_path(title, inputs):
    frame = make((title, 150, 65), ("巡猎", 484, 693), ("确认", 1699, 966))
    for x in (484, 960, 1436):
        frame.image.paste("white", (x - 160, 520, x + 160, 850))
    icon = rooms.cards._template("new_blessing" if title == "选择祝福" else "new_relic")
    frame.image.paste(Image.fromarray(icon), (1320, 270))
    inputs.observe.return_value = frame
    assert rooms.step(frame, "黄金与机械", {"path": "巡猎"})
    assert inputs.click.call_args_list == [call(1436, 458), call(1699, 966)]


def test_formation_task_prioritizes_matching_path_over_new_blessing(inputs):
    view = make(("选择祝福", 151, 80), ("体验：丢失的记忆", 552, 491), ("云镝逐步离", 1368, 490),
                ("「记忆」", 552, 744), ("「丰饶」", 960, 744), ("「巡猎」", 1368, 744),
                ("未收录", 552, 326), ("确认", 1700, 972))
    inputs.observe.return_value = view
    assert rooms.step(view, "寰宇蝗灾", {"path": "巡猎", "target": "累计获得4个回响构音"})
    assert inputs.click.call_args_list == [call(1368, 458), call(1700, 972)]


def test_selects_path_then_rechecks_confirmation(inputs):
    frame = make(("选择祝福", 150, 65), ("巡猎", 1198, 693), ("确认", 1699, 966))
    for x in (722, 1198):
        frame.image.paste("white", (x - 160, 520, x + 160, 560))
    inputs.observe.side_effect = [frame, make(("确认", 1699, 966), ("取消", 1000, 966))]
    assert rooms.step(frame, "寰宇蝗灾", {"path": "巡猎"})
    inputs.click.assert_called_once_with(1198, 458)


def test_short_blessing_name_missing_but_all_paths_visible(inputs):
    view = make(("选择祝福", 151, 80), ("体验：丢失的记忆", 552, 491), ("云镝逐步离", 1368, 490),
                ("「记忆]", 552, 744), ("「丰饶】", 960, 744), ("「巡猎]", 1368, 744), ("确认", 1700, 972))
    inputs.observe.return_value = view
    assert rooms.step(view, "寰宇蝗灾", {"path": "巡猎"})
    assert inputs.click.call_args_list == [call(1368, 458), call(1700, 972)]


def discard_page():
    view = make(("寰宇蝗灾", 144, 52), ("丢弃祝福", 152, 80), ("请选择要丢弃的祝福", 960, 126),
                ("确认", 1700, 972), ("帝弓断空彻太清", 552, 491), ("桑弧蓬矢", 960, 491),
                ("丰饶众生，一法界心", 1368, 492), ("「巡猎】", 552, 744), ("「巡猎]", 960, 744),
                ("「丰饶】", 1368, 744))
    for x, color in ((552, "orange"), (960, "silver"), (1368, "orange")):
        view.image.paste(color, (x-150, 520, x+150, 550))
    return view


def discard_prompt(text):
    return make(("提示", 960, 414), (text, 956, 526), ("取消", 770, 672), ("确认", 1188, 672))


def test_forced_discard_keeps_gold_and_checks_confirmation(inputs):
    view = discard_page()
    inputs.observe.side_effect = [view, view, discard_prompt("确认丢弃祝福「桑弧蓬矢」？")]
    assert rooms.step(view, "寰宇蝗灾", {"path": "巡猎"})
    assert inputs.click.call_args_list == [call(960, 458), call(1700, 972), call(1188, 672)]


@pytest.mark.parametrize("prompt", ["确认丢弃祝福「帝弓断空彻太清」？", "是否放弃当前进度？"])
def test_discard_other_prompt_never_confirmed(inputs, prompt):
    view = discard_page()
    inputs.observe.side_effect = [view, view, discard_prompt(prompt)]
    with pytest.raises(rooms.Intervention):
        rooms.step(view, "寰宇蝗灾", {})
    assert inputs.click.call_args_list == [call(960, 458), call(1700, 972)]


def test_discard_refuses_changed_cards_and_other_modes(inputs):
    view = discard_page()
    assert not rooms.step(view, "黄金与机械", {})
    inputs.observe.return_value = make(("寰宇蝗灾", 144, 52), ("选择祝福", 152, 80))
    assert not rooms.step(view, "寰宇蝗灾", {})
    inputs.click.assert_not_called()


def test_changed_card_page_is_not_clicked(inputs):
    frame = make(("选择祝福", 150, 65), ("巡猎", 960, 693))
    inputs.observe.return_value = make(("选择奇物", 150, 65), ("确认", 1699, 966))
    assert not rooms.step(frame, "黄金与机械", {})
    inputs.click.assert_not_called()


def test_event_choice_uses_path(inputs):
    frame = make(("事件", 125, 83), ("获得1个奇物", 1455, 389), ("【巡猎】击破", 1550, 720))
    assert rooms.step(frame, "寰宇蝗灾", {"path": "巡猎"})
    inputs.click.assert_called_once_with(1550, 720)


def test_event_arrow_takes_precedence_over_dialogue(inputs):
    frame = make(("事件", 128, 80), ("模拟宇宙", 1388, 552), ("「你可以获得奇物。」", 1581, 588),
                 ("【巡猎】", 1550, 620))
    with Image.open("./assets/images/screen/divergent_universe/event_next.png") as arrow:
        frame.image.paste(arrow, (1568, 722))
    assert rooms.step(frame, "黄金与机械", {"path": "巡猎"})
    inputs.click.assert_called_once_with(1578, 729)


def test_event_narration_during_transition_is_not_an_option(inputs):
    frame = make(("事件", 128, 80), ("模拟宇宙", 1388, 552), ("「好吧，", 1581, 588),
                 ("你可以获得一个奇物。」", 1550, 620))
    assert not rooms.step(frame, "黄金与机械", {})
    inputs.click.assert_not_called()


@pytest.mark.parametrize("labels", [
    [("第二位面-区域-战斗", 240, 36), ("取消", 743, 711), ("确认", 1130, 711)],
    [("区域-事件", 240, 36), ("F", 1090, 601), ("沉浸奖励", 1260, 615), ("事件", 1230, 665)],
    [("事件", 131, 84), ("消耗1个沉浸器", 1570, 350), ("确定", 1670, 915)],
    [("确认", 1640, 903)],
    [("投掷骰子", 1000, 695), ("确定", 1567, 955)],
    [("结束并结算", 1350, 980), ("继续进度", 1655, 980)],
    [("选择祝福", 160, 80)],
    [],
])
def test_unrecognized_or_protected_page_has_no_inputs(labels, inputs):
    assert not rooms.step(make(*labels), "黄金与机械", {})
    assert not inputs.mock_calls


def test_field_interaction_requires_prompt(inputs):
    frame = make(("第一位面", 100, 28), ("区域-休整", 249, 28), ("觐见装置", 1280, 601), ("F", 1090, 610))
    assert rooms.step(frame, "寰宇蝗灾", {})
    inputs.key.assert_called_once_with("f")


@pytest.mark.parametrize("x,move", [(240, "a"), (960, "w"), (1290, "d")])
def test_event_approach_is_short_and_uses_position(x, move, inputs, monkeypatch):
    frame = make(("第一位面-区域-事件", 135, 32))
    monkeypatch.setattr(rooms, "_event_x", lambda frame: x)
    assert rooms.step(frame, "黄金与机械", {})
    assert inputs.hold.call_args.args[0] == move
    assert inputs.hold.call_args.args[1] <= .65


def test_cleared_combat_area_navigates_to_exit(inputs):
    frame = make(("第一位面-区域-战斗", 135, 32), ("觐见装置", 480, 302))
    assert rooms.step(frame, "黄金与机械", {})
    inputs.hold.assert_called_once_with("a", .4)
    inputs.attack.assert_not_called()
    frame.target_locked = True
    inputs.observe.return_value = frame
    assert rooms.step(frame, "黄金与机械", {})
    inputs.attack.assert_called_once()


@pytest.mark.parametrize("still_disabled", [True, False])
def test_battle_only_toggles_when_still_disabled(still_disabled, inputs):
    frame, after = make(), make()
    frame.battle = after.battle = True
    frame.match = Mock(return_value=(80, 910))
    after.match = Mock(return_value=(80, 910) if still_disabled else None)
    inputs.observe.return_value = after
    assert rooms.step(frame, "寰宇蝗灾", {})
    assert inputs.key.call_args_list == ([call("v")] if still_disabled else [])


def test_return_from_results(inputs):
    assert rooms.step(make(("返回主界面", 961, 970)), "寰宇蝗灾", {})
    inputs.click.assert_called_once_with(961, 970)


def test_opening_trailblaze_reward_followed_by_confirmation(inputs):
    frame = make(("黄金与机械", 152, 52), ("前次探索已通过1个区域，本次探索将获得「开拓」的祝福", 960, 148),
                 ("获得1个奇物", 492, 598), ("获得1个1-2星祝福", 913, 598), ("获得150宇宙碎片", 1297, 598),
                 ("开拓", 572, 803), ("开拓", 960, 802), ("开拓", 1350, 803), ("确认", 960, 978))
    inputs.observe.return_value = frame
    assert rooms.step(frame, "黄金与机械", {"target": "获得奇物"})
    assert inputs.click.call_args_list == [call(492, 598), call(960, 978)]


def test_old_relic_cards_have_no_colored_bands(inputs):
    frame = make(("选择奇物", 152, 80), ("选择奇物", 959, 120), ("··血锦之纪徽章··", 492, 298),
                 ("混沌特效灵药··", 970, 298), ("天外重声大碟··", 1442, 298), ("确认选择", 1672, 972))
    inputs.observe.return_value = frame
    assert rooms.step(frame, "黄金与机械", {"target": "天外重声大碟"})
    assert inputs.click.call_args_list == [call(1430, 458), call(1672, 972)]


@pytest.mark.parametrize("x,rotation", [(91, -240), (185, 240)])
def test_swarm_turns_toward_single_side_enemy_despite_red_specks(inputs, x, rotation):
    view = make(("战斗", 80, 28), ("状态效果", 1816, 244))
    view.image.paste("cyan", (125, 104, 155, 132))
    view.image.paste("red", (x, 153, x+7, 159))
    view.image.paste("red", (x, 136, x+1, 139))
    assert rooms.step(view, "寰宇蝗灾", {"enemy_scan": 1})
    inputs.turn.assert_called_once_with(rotation)
    inputs.hold.assert_not_called()
    inputs.attack.assert_not_called()
    view.image.paste("red", (100, 188, 107, 194))
    assert rooms._enemy_direction(ui.Frame(view.image, view.labels), ignore_trail=True) is None


def test_locked_enemy_walks_before_attack_and_rechecks_after_transition(inputs):
    frame = make(("战斗", 80, 28), ("战斗", 81, 28), ("状态效果", 1816, 244), ("等级78裂界造物", 961, 60))
    inputs.observe.return_value = frame
    assert rooms.step(frame, "黄金与机械", {})
    assert inputs.mock_calls == [call.hold("w", .65), call.observe(), call.attack()]
    inputs.reset_mock()
    inputs.observe.return_value = make(("战斗开始", 960, 181))
    assert rooms.step(frame, "黄金与机械", {})
    inputs.attack.assert_not_called()


@pytest.mark.parametrize("enemy_y,scene_moved,move", [
    (136, False, "a"), (166, False, "d"), (136, True, None), (151, False, None),
])
def test_stuck_at_wall_sidestep_towards_distant_target(enemy_y, scene_moved, move, inputs):
    labels = (("战斗", 80, 28), ("状态效果", 1816, 244), ("等级78裂界造物", 961, 60))
    frame, near = make(*labels), make(*labels)
    for f in (frame, near):
        f.image.paste("gray", (320, 330, 1560, 470))
        f.image.paste("cyan", (160, 136, 188, 166))
        f.image.paste("red", (195, enemy_y-2, 201, enemy_y+2))
    if scene_moved:
        near.image.paste("white", (320, 330, 1560, 470))
    inputs.observe.return_value = near
    assert rooms.step(frame, "黄金与机械", {})
    assert inputs.mock_calls == [call.hold("w", .65), call.observe(),
                                 call.hold(move, .65) if move else call.attack()]


def test_trade_walks_past_merchant_without_shopping(inputs):
    view = make(("交易", 80, 28), ("状态效果", 1811, 244), ("螺丝咕姆", 1266, 613),
                ("F", 1090, 612), ("勤见装置", 860, 334))
    assert rooms.step(view, "黄金与机械", {})
    inputs.hold.assert_called_once_with("w", .55)
    inputs.key.assert_not_called()


@pytest.mark.parametrize("kind", ["交易", "休整"])
def test_swarm_trade_only_opens_one_unambiguous_merchant(inputs, kind):
    labels = ((kind, 80, 28), ("状态效果", 1811, 244), ("螺丝咕姆", 1266, 613), ("F", 1090, 612))
    goal = {"shop_enabled": True}
    moved = rooms.step(make(*labels, ("复活装置", 1266, 677)), "寰宇蝗灾", goal)
    if kind == "休整":
        inputs.hold.assert_called_once_with("d", 1.05)
    else:
        assert not moved
    inputs.key.assert_not_called()
    assert rooms.step(make(*labels), "寰宇蝗灾", goal)
    assert goal["merchant"] == "螺丝咕姆"
    assert not rooms.step(make(*labels), "寰宇蝗灾", goal)
    inputs.key.assert_called_once_with("f")


def test_trade_leaves_screwllum_only_after_shop_with_visible_exit(inputs, monkeypatch):
    labels = (("交易", 80, 28), ("状态效果", 1811, 244), ("螺丝咕姆", 1266, 614), ("F", 1090, 612))
    goal = {"shop_visited": True, "leaving_shop": True}
    locate = Mock(side_effect=[None, 1500, 1146, 1146])
    monkeypatch.setattr(rooms.audience, "locate", locate)
    assert not rooms.step(make(*labels, ("下载装置", 1266, 677)), "寰宇蝗灾", goal)
    assert not rooms.step(make(*labels), "黄金与机械", goal)
    assert not rooms.step(make(*labels), "寰宇蝗灾", goal)
    assert not rooms.step(make(*labels), "寰宇蝗灾", goal)
    assert rooms.step(make(*labels), "寰宇蝗灾", goal)
    assert rooms.step(make(*labels), "寰宇蝗灾", goal)
    assert not rooms.step(make(*labels), "寰宇蝗灾", goal)
    assert inputs.hold.call_args_list == [call("w", .85)] * 2
    inputs.key.assert_not_called()


@pytest.mark.parametrize("title", ["休整", "·休整", "，休整"])
def test_swarm_rest_can_pass_download_after_four_shop_steps(inputs, title):
    labels = ((title, 80, 28), ("状态效果", 1811, 244), ("F", 1090, 612), ("下载装置", 1266, 613))
    goal = {"shop_enabled": True, "shop_steps": 4}
    for _ in range(4):
        assert rooms.step(make(*labels), "寰宇蝗灾", goal)
    assert not rooms.step(make(*labels), "寰宇蝗灾", goal)
    assert not rooms.step(make(*labels), "寰宇蝗灾", {"shop_enabled": True, "shop_steps": 10})
    assert inputs.hold.call_args_list == [call("w", .93)] * 4
    inputs.key.assert_not_called()


def test_rest_merchant_can_appear_while_walking_to_exit(inputs, monkeypatch):
    view = make(("休整", 80, 28), ("状态效果", 1811, 244), ("觐见装置", 915, 330))
    merchant = Mock(side_effect=[None, None, 1390])
    monkeypatch.setattr(rooms, "_merchant_x", merchant)
    goal = {"shop_enabled": True}
    for _ in range(3):
        assert rooms.step(view, "寰宇蝗灾", goal)
    assert inputs.hold.call_args_list == [call("w", .5), call("w", .5), call("d", .63)]
    inputs.key.assert_not_called()


def test_rest_merchant_alternating_sides_advances_then_rechecks_prompt(inputs, monkeypatch):
    labels = (("·休整", 80, 28), ("状态效果", 1811, 244))
    merchant = Mock(side_effect=[720, 735, 1157])
    monkeypatch.setattr(rooms, "_merchant_x", merchant)
    goal = {"shop_enabled": True}
    for _ in range(3):
        assert rooms.step(make(*labels), "寰宇蝗灾", goal)
    assert inputs.hold.call_args_list == [call("a", .36), call("a", .36), call("w", .5)]
    assert goal["shop_steps"] == 3
    assert rooms.step(make(*labels, ("F", 1090, 612), ("黑塔", 1266, 613)), "寰宇蝗灾", goal)
    inputs.key.assert_called_once_with("f")
    assert merchant.call_count == 3


@pytest.mark.parametrize("kind,limit", [("休整", 4), ("交易", 2)])
def test_missing_merchant_does_not_delay_departure(inputs, monkeypatch, kind, limit):
    view = make((kind, 80, 28), ("状态效果", 1811, 244), ("觐见装置", 915, 330))
    merchant = Mock(return_value=None)
    monkeypatch.setattr(rooms, "_merchant_x", merchant)
    goal = {"shop_enabled": True}
    for _ in range(6):
        assert rooms.step(view, "寰宇蝗灾", goal)
    assert merchant.call_count == limit
    assert inputs.hold.call_args_list == [call("w", .5)] * 6
    inputs.key.assert_not_called()


def test_swarm_blank_finds_event_before_device_and_leaves_when_gone(inputs, monkeypatch):
    view = make(("空白", 80, 28), ("状态效果", 1811, 244), ("觐见装置", 915, 345))
    event = Mock(side_effect=[1510, None])
    monkeypatch.setattr(rooms, "_event_x", event)
    goal = {}
    assert rooms.step(view, "寰宇蝗灾", goal)
    assert rooms.step(view, "寰宇蝗灾", goal)
    assert inputs.hold.call_args_list == [call("d", .4), call("w", .5)]
    inputs.key.assert_not_called()
    assert rooms.step(view, "黄金与机械", {})
    assert event.call_count == 2


def test_spend_only_recognized_run_fragments(inputs):
    labels = [("事件", 128, 80), ("查看已有祝福", 1579, 66), ("米购买一个钻石盒。", 1474, 284)]
    view = make(*labels, ("消耗10宇宙碎片，获得1个奖励", 1577, 326))
    assert rooms.step(view, "黄金与机械", {})
    inputs.click.assert_called_once_with(1577, 326)
    assert not rooms.step(make(*labels, ("消耗10星琼，获得1个奖励", 1577, 326)), "黄金与机械", {})
    assert inputs.click.call_count == 1


def test_cognition_must_never_fall_back_to_event_first_option(inputs):
    view = make(("事件", 128, 80), ("自我认知提升20。", 1456, 447),
                ("自我认知降低20。", 1456, 624), ("确定", 1704, 498))
    assert not rooms.step(view, "黄金与机械", {})
    inputs.click.assert_not_called()


def test_adventure_never_starts_timed_challenge(inputs):
    view = make(("冒险", 80, 28), ("状态效果", 1811, 244), ("开始挑战", 1266, 613),
                ("F", 1090, 612), ("勤见装置", 944, 336))
    with pytest.raises(rooms.Intervention, match="限时挑战"):
        rooms.step(view, "黄金与机械", {})
    inputs.key.assert_not_called()
    inputs.hold.assert_not_called()


def test_swarm_pot_challenge_walks_past_download_and_collects_chest(inputs):
    labels = (("冒险", 80, 28), ("状态效果", 1811, 244), ("F", 1090, 612))
    goal = {"pot_challenge": True}
    assert rooms.step(make(*labels, ("下载装置", 1266, 613)), "寰宇蝗灾", goal)
    inputs.key.assert_not_called()
    assert rooms.step(make(*labels, ("开始挑战", 1266, 613)), "寰宇蝗灾", goal)
    assert goal.get("pot_started")
    assert rooms.step(make(*labels, ("普通战利品", 1278, 613)), "寰宇蝗灾", goal)
    assert inputs.key.call_args_list == [call("f"), call("f")]


def test_adventure_portal_blocked_but_device_after_manual_challenge_usable(inputs):
    view = make(("战斗", 80, 28), ("状态效果", 1811, 244), ("区域-冒险", 1266, 613), ("F", 1090, 612))
    with pytest.raises(rooms.Intervention, match="冒险"):
        rooms.step(view, "寰宇蝗灾", {})
    inputs.key.assert_not_called()
    view = make(("冒险", 80, 28), ("状态效果", 1811, 244), ("觐见装置", 1266, 613), ("F", 1090, 612))
    assert rooms.step(view, "黄金与机械", {})
    inputs.key.assert_called_once_with("f")


def test_obstacle_near_event_causes_side_step_then_forward(inputs, monkeypatch):
    view = make(("事件·异常", 106, 28), ("状态效果", 1811, 244))
    view.image.paste("white", (400, 330, 625, 675))
    monkeypatch.setattr(rooms, "_event_x", lambda f: 850)
    goal = {}
    for _ in range(3):
        assert rooms.step(view, "黄金与机械", goal)
    assert inputs.hold.call_args_list == [call("w", .5), call("d", .75), call("w", .95)]


def test_lost_exit_attempts_two_offsets_then_stops(inputs, monkeypatch):
    view = make(("事件", 80, 28), ("状态效果", 1811, 244))
    view.image.paste("white", (450, 340, 1350, 685))
    monkeypatch.setattr(rooms, "_event_x", lambda f: None)
    goal = {}
    with pytest.raises(rooms.Intervention, match="出口受阻"):
        for _ in range(12):
            rooms.step(view, "黄金与机械", goal)
    assert [action.args[0] for action in inputs.hold.call_args_list] == ["w", "s", "d", "w", "s", "a", "w"]


def test_retrace_once_after_passing_device(inputs):
    view = make(("事件", 80, 28), ("状态效果", 1811, 244))
    goal = {}
    for marker in (824, None, 824, None):
        assert rooms._search_exit(view, goal, marker)
    assert inputs.hold.call_args_list == [call("w", .5), call("s", .55), call("w", .5), call("w", .65)]


def test_exit_reappearing_after_backstep_cancels_sidestep(inputs, monkeypatch):
    view = make(("事件", 80, 28), ("状态效果", 1811, 244), ("觐见装置", 920, 337))
    monkeypatch.setattr(rooms, "_event_x", lambda f: None)
    goal = {"exit_side": "d"}
    assert rooms.step(view, "黄金与机械", goal)
    assert "exit_side" not in goal
    inputs.hold.assert_called_once_with("w", .5)


@pytest.mark.parametrize("room", ("战斗", "事件·虫群", "战斗·虫群", "首领", "首领·虫群", "休整"))
def test_combat_corner_stops_rotating_when_device_appears(inputs, monkeypatch, room):
    monkeypatch.setattr(rooms, "_event_x", lambda f: None)
    corner = make((room, 80, 28), ("状态效果", 1811, 244))
    corner.image.paste("white", (450, 340, 1350, 685))
    goal = {}
    for _ in range(3 if room == "战斗" else 4):
        assert rooms.step(corner, "寰宇蝗灾", goal)
    assert inputs.turn_left.call_count == 2
    if room != "战斗":
        assert inputs.hold.call_args_list == [call("w", .65), call("s", .85)]
    assert rooms.step(make((room, 80, 28), ("状态效果", 1811, 244),
                           ("位面传送装置" if room == "首领" else "勤见装置", 920, 337)), "寰宇蝗灾", goal)
    assert inputs.turn_left.call_count == 2
    assert "exit_scan" not in goal
    inputs.hold.assert_called_with("w", .5)


@pytest.mark.parametrize("room", ("战斗", "事件·虫群", "战斗·虫群"))
def test_combat_corner_search_is_bounded(inputs, monkeypatch, room):
    monkeypatch.setattr(rooms, "_event_x", lambda f: None)
    corner = make((room, 80, 28), ("状态效果", 1811, 244))
    corner.image.paste("white", (450, 340, 1350, 685))
    goal = {}
    with pytest.raises(rooms.Intervention, match="未找到出口"):
        for _ in range(26):
            rooms.step(corner, "寰宇蝗灾", goal)
    assert inputs.turn_left.call_count == (19 if "虫群" in room else 14)
    expected = [call("w", .65)]
    if "虫群" in room:
        expected.extend([call("s", .85), call("w", .65), call("w", .65), call("w", .55)])
    assert inputs.hold.call_args_list == expected


def test_swarm_event_backstep_rechecks_device_before_turning(inputs, monkeypatch):
    monkeypatch.setattr(rooms, "_event_x", lambda f: None)
    labels = (("事件·虫群", 106, 28), ("状态效果", 1811, 244))
    corner = make(*labels)
    corner.image.paste("white", (450, 340, 1350, 685))
    goal = {}
    assert rooms.step(corner, "寰宇蝗灾", goal)
    assert rooms.step(corner, "寰宇蝗灾", goal)
    assert inputs.hold.call_args_list == [call("w", .65), call("s", .85)]
    device = make(*labels, ("勤见装置", 920, 337))
    assert rooms.step(device, "寰宇蝗灾", goal)
    assert "exit_scan" not in goal
    inputs.turn_left.assert_not_called()
    inputs.hold.assert_called_with("w", .5)


def test_swarm_event_failed_backstep_does_not_start_scan(inputs, monkeypatch):
    monkeypatch.setattr(rooms, "_event_x", lambda f: None)
    corner = make(("事件·虫群", 106, 28), ("状态效果", 1811, 244))
    corner.image.paste("white", (450, 340, 1350, 685))
    inputs.hold.side_effect = [True, False]
    goal = {}
    assert rooms.step(corner, "寰宇蝗灾", goal)
    with pytest.raises(rooms.Intervention, match="未能从墙边退回"):
        rooms.step(corner, "寰宇蝗灾", goal)
    assert "exit_scan" not in goal
    inputs.turn_left.assert_not_called()


def test_swarm_event_interaction_after_backstep_cancels_pending_scan(inputs):
    device = make(("事件·虫群", 106, 28), ("状态效果", 1811, 244),
                  ("F", 1096, 611), ("勤见装置", 1266, 613))
    goal = {"exit_scan": 0}
    assert rooms.step(device, "寰宇蝗灾", goal)
    inputs.key.assert_called_once_with("f")
    assert "exit_scan" not in goal
    inputs.turn_left.assert_not_called()
    inputs.hold.assert_not_called()


def test_event_barrier_requires_looking_around(inputs, monkeypatch):
    monkeypatch.setattr(rooms, "_event_x", lambda f: None)
    view = make(("事件", 80, 28), ("状态效果", 1811, 244))
    view.image.paste("orange", (300, 340, 1350, 385))
    assert rooms.step(view, "寰宇蝗灾", {})
    inputs.turn_left.assert_called_once()
    inputs.hold.assert_not_called()


def test_boss_device_clipped_at_left_edge_does_not_trigger_interaction(inputs):
    view = make(("首领", 82, 28), ("状态效果", 1811, 244), ("装置", 20, 322))
    goal = {}
    assert rooms.step(view, "寰宇蝗灾", goal)
    assert rooms.step(view, "寰宇蝗灾", goal)
    assert inputs.hold.call_args_list == [call("a", .55), call("w", .65)]
    inputs.key.assert_not_called()


def test_rest_area_bypasses_herta_towards_device(inputs):
    view = make(("休整", 82, 28), ("状态效果", 1811, 244), ("勤见装置", 192, 329),
                ("F", 1096, 611), ("黑塔", 1240, 614))
    assert rooms.step(view, "寰宇蝗灾", {})
    inputs.hold.assert_called_once_with("a", .55)
    inputs.key.assert_not_called()


def test_blocked_side_step_moves_past_counter(inputs):
    view = make(("战斗", 80, 28), ("状态效果", 1811, 244), ("勤见装置", 802, 337))
    goal = {}
    for _ in range(2):
        assert rooms.step(view, "寰宇蝗灾", goal)
    assert inputs.hold.call_args_list == [call("a", .2), call("w", .5)]


def test_final_arena_walks_towards_slightly_off_center_device(inputs):
    goal = {}
    for x in (762, 758, 761, 750, 749):
        view = make(("首领·虫群", 80, 28), ("状态效果", 1811, 244), ("觐见装置", x, 326))
        assert rooms.step(view, "寰宇蝗灾", goal)
    assert inputs.hold.call_args_list == [call("w", .5)] * 5


def test_oscillating_device_marker_triggers_detour(inputs):
    goal = {}
    for x in (832, 722, 828, 786, 816, 822, 1100):
        view = make(("战斗", 80, 28), ("状态效果", 1811, 244), ("勤见装置", x, 326))
        assert rooms.step(view, "寰宇蝗灾", goal)
    assert inputs.hold.call_args_list[-3:] == [call("s", .45), call("a", 1.05), call("w", .9)]


def test_stuck_before_visible_device_walks_around_table(inputs, monkeypatch):
    view = make(("事件", 80, 28), ("状态效果", 1811, 244), ("勤见装置", 850, 336))
    view.image.paste("white", (450, 340, 1350, 685))
    monkeypatch.setattr(rooms, "_event_x", lambda f: None)
    goal = {}
    for _ in range(3):
        assert rooms.step(view, "寰宇蝗灾", goal)
    assert inputs.hold.call_args_list == [call("w", .5), call("a", .85), call("w", .9)]


def test_stuck_after_attacking_nearby_enemy_repositions_then_stops(inputs):
    view = make(("精英", 80, 28), ("等级56自动机兵·灰熊", 962, 59), ("状态效果", 1811, 244))
    view.image.paste("white", (450, 340, 1350, 685))
    inputs.observe.return_value = view
    goal = {}
    with pytest.raises(rooms.Intervention, match="调整站位"):
        for _ in range(10):
            rooms.step(view, "寰宇蝗灾", goal)
    assert inputs.attack.call_count == 4
    assert [c.args[0] for c in inputs.hold.call_args_list if c.args[0] != "w"] == ["d", "a", "s"]


def test_rest_area_can_pass_but_not_activate_downloader(inputs):
    hud = (("休整", 80, 28), ("状态效果", 1811, 244), ("复活装置", 722, 330), ("下载装置", 1220, 330))
    assert rooms.step(make(*hud), "寰宇蝗灾", {})
    inputs.hold.assert_called_once_with("w", .65)
    assert not rooms.step(make(*hud, ("下载装置", 1266, 613), ("F", 1090, 612)), "寰宇蝗灾", {})
    inputs.key.assert_not_called()


@pytest.mark.parametrize("positions", [(494,), (388, 599), (304, 496, 676), (222, 392, 575, 767)])
def test_swarm_chapter_options_require_paired_descriptions(inputs, positions):
    labels = [("寰宇蝗灾", 143, 52), ("事件", 128, 80), ("查看已有祝福", 1578, 65), ("秘闻", 210, 895)]
    labels.extend(("叙述", 1510, y) for y in positions)
    assert not rooms.step(make(*labels), "寰宇蝗灾", {})
    inputs.click.assert_not_called()
    labels.extend(("注解", 1500, y+42) for y in positions)
    assert rooms.step(make(*labels), "寰宇蝗灾", {})
    inputs.click.assert_called_once_with(1510, positions[0])


def test_swarm_chapter_chooses_path_title_over_description(inputs):
    view = make(("寰宇蝗灾", 143, 52), ("事件", 128, 80), ("查看已有祝福", 1578, 65), ("秘闻", 210, 895),
                ("抉择", 1510, 388), ("关于毁灭的故事", 1500, 430),
                ("毁灭", 1510, 599), ("注解", 1500, 641))
    assert rooms.step(view, "寰宇蝗灾", {"path": "毁灭"})
    inputs.click.assert_called_once_with(1510, 599)


@pytest.mark.parametrize("missing", [222, 767])
def test_swarm_chapter_incomplete_four_options_are_not_a_pair(inputs, missing):
    labels = [("寰宇蝗灾", 143, 52), ("事件", 128, 80), ("查看已有祝福", 1578, 65), ("秘闻", 210, 895)]
    for y in (222, 392, 575, 767):
        labels.append(("毁灭" if y == 392 else "叙述", 1510, y))
        if y != missing:
            labels.append(("注解", 1500, y+42))
    assert not rooms.step(make(*labels), "寰宇蝗灾", {"path": "毁灭"})
    inputs.click.assert_not_called()


def gap_with_diamond(x, y=348, *, core="white"):
    view = make(("命途狭间", 110, 28), ("状态效果", 1811, 244))
    draw = ImageDraw.Draw(view.image)
    draw.rectangle((40, 296, 1599, 395), fill="#56545c")
    draw.polygon([(x, y-26), (x+26, y), (x, y+26), (x-26, y)],
                 fill="#201e22", outline="#efd698", width=4)
    draw.ellipse((x-6, y-6, x+6, y+6), fill=core)
    return view


@pytest.mark.parametrize("x,action", [(256, call.turn(-262)), (1360, call.turn(200)), (820, call.hold("w", .83))])
def test_gap_diamond_guides_movement_before_apparent_gate(inputs, x, action):
    view = gap_with_diamond(x)
    view.image.paste("white", (910, 354, 1010, 569))
    assert rooms.step(view, rooms.SWARM, {})
    assert inputs.mock_calls == [action]


def test_gap_diamond_requires_white_core_at_marker_height():
    assert rooms._gap_diamond(gap_with_diamond(560, core="#d69510")) is None
    assert rooms._gap_diamond(gap_with_diamond(560, y=366)) is None


def test_gap_diamond_stops_if_no_prompt_and_yields_to_audience(inputs):
    goal = {"exit_gap_approach": 13}
    view = gap_with_diamond(960)
    assert rooms.step(view, rooms.SWARM, goal)
    with pytest.raises(rooms.Intervention, match="觐见"):
        rooms.step(view, rooms.SWARM, goal)
    prompt = make(("命途狭间", 110, 28), ("状态效果", 1811, 244), ("F", 1090, 612), ("觐见", 1266, 613))
    assert rooms.step(prompt, rooms.SWARM, goal)
    assert goal["exit_gap_leaving"] and "exit_gap_approach" not in goal
    assert inputs.mock_calls == [call.hold("w", .83), call.key("f")]


@pytest.mark.parametrize("x,move,duration", [(200, "a", 1.4), (970, "w", .65), (1390, "d", 1.0)])
def test_swarm_path_gap_approaches_single_light(inputs, x, move, duration):
    view = make(("命途狭间", 110, 28), ("状态效果", 1811, 244))
    view.image.paste("white", (x-10, 340, x+10, 350))
    assert rooms.step(view, "寰宇蝗灾", {})
    assert inputs.mock_calls == [call.hold(move, duration)]


@pytest.mark.parametrize("x,move", [(620, "a"), (1320, "d")])
def test_swarm_path_gap_prefers_open_gate_over_small_light(inputs, x, move):
    view = make(("命途狭间", 110, 28), ("状态效果", 1811, 244))
    view.image.paste("white", (x-42, 230, x+42, 480))
    view.image.paste("white", (1920-x-10, 340, 1920-x+10, 350))
    assert rooms.step(view, "寰宇蝗灾", {})
    assert inputs.mock_calls == [call.hold(move, .65)]


@pytest.mark.parametrize("x,move,seconds", [(1100, "d", 140/510), (740, "a", 220/510), (990, "w", .65)])
def test_swarm_open_gate_reduces_overshoot_and_ignores_background_light(inputs, x, move, seconds):
    view = make(("命途狭间", 110, 28), ("状态效果", 1811, 244))
    view.image.paste("white", (x-74, 150, x+74, 539))
    view.image.paste("white", (378, 338, 396, 352))
    assert rooms.step(view, "寰宇蝗灾", {})
    inputs.hold.assert_called_once_with(move, seconds)


def test_swarm_gap_turns_only_when_sidestep_did_not_help(inputs):
    def light(x):
        view = make(("命途狭间", 110, 28), ("状态效果", 1811, 244))
        view.image.paste("white", (x-10, 340, x+10, 350))
        return view

    goal = {}
    for x in (650, 732, 726, 945):
        assert rooms.step(light(x), "寰宇蝗灾", goal)
    assert inputs.mock_calls == [call.hold("a", 310/430), call.hold("a", 228/430),
                                 call.turn(-192), call.hold("w", .65)]
    assert "exit_gap_turns" not in goal


def test_swarm_gap_stops_after_two_failed_corrections(inputs):
    view = make(("命途狭间", 110, 28), ("状态效果", 1811, 244))
    view.image.paste("white", (1180, 340, 1200, 350))
    goal = {}
    for _ in range(5):
        assert rooms.step(view, "寰宇蝗灾", goal)
    with pytest.raises(rooms.Intervention, match="光点"):
        rooms.step(view, "寰宇蝗灾", goal)
    assert inputs.turn.call_args_list == [call(189)] * 2
    inputs.key.assert_not_called()


@pytest.mark.parametrize("choice", ["觐见", "离开"])
def test_swarm_path_gap_prompt_must_be_unambiguous_and_in_correct_area(inputs, choice):
    prompt = (("状态效果", 1811, 244), ("F", 1090, 612), (choice, 1266, 613))
    assert not rooms.step(make(("休整", 80, 28), *prompt), "寰宇蝗灾", {})
    assert not rooms.step(make(("命途狭间", 110, 28), *prompt, ("事件", 1266, 667)), "寰宇蝗灾", {})
    assert rooms.step(make(("命途狭间", 110, 28), *prompt), "寰宇蝗灾", {})
    assert inputs.mock_calls == [call.key("f")]


def test_after_audience_turn_past_white_hair_until_gate_appears(inputs):
    hud = (("命途狭间", 110, 28), ("状态效果", 1811, 244))
    goal = {}
    assert rooms.step(make(*hud, ("F", 1090, 612), ("觐见", 1266, 613)), rooms.SWARM, goal)
    hidden = make(*hud)
    hidden.image.paste("white", (904, 372, 1016, 570))
    assert rooms.step(hidden, rooms.SWARM, goal)
    inputs.turn.assert_called_once_with(-228)
    inputs.hold.assert_not_called()
    side = make(*hud)
    side.image.paste("white", (330, 135, 374, 458))
    assert rooms.step(side, rooms.SWARM, goal)
    inputs.turn.assert_called_with(-225)
    front = make(*hud)
    for x in (840, 1040):
        front.image.paste("white", (x, 180, x+35, 466))
    assert rooms.step(front, rooms.SWARM, goal)
    inputs.hold.assert_called_once_with("w", .45)
    assert rooms.step(make(*hud, ("F", 1090, 612), ("离开", 1266, 613)), rooms.SWARM, goal)
    assert not goal["exit_gap_leaving"]
    assert inputs.key.call_args_list == [call("f"), call("f")]


def test_gap_scan_has_an_upper_limit(inputs):
    goal = {"exit_gap_leaving": True, "exit_gap_scan": 22}
    with pytest.raises(rooms.Intervention, match="传送门"):
        rooms.step(make(("命途狭间", 110, 28), ("状态效果", 1811, 244)), rooms.SWARM, goal)
    assert not inputs.mock_calls


def test_keyboard_only_gap_before_and_after_audience(monkeypatch, inputs):
    monkeypatch.setattr(rooms.turn_mode, "can_turn", lambda: False)
    hud = (("命途狭间", 110, 28), ("状态效果", 1811, 244))
    goal = {}
    assert rooms.step(gap_with_diamond(1360), rooms.SWARM, goal)
    assert rooms.step(make(*hud, ("F", 1090, 612), ("觐见", 1266, 613)), rooms.SWARM, goal)
    assert rooms.step(make(*hud), rooms.SWARM, goal)
    left = make(*hud)
    left.image.paste("white", (330, 135, 374, 458))
    assert rooms.step(left, rooms.SWARM, goal)
    assert inputs.mock_calls == [call.hold("d", .65), call.key("f"), call.hold("s", 1.15), call.hold("a", .65)]


def test_keyboard_only_advancing_marker_avoids_false_detour(monkeypatch, inputs):
    monkeypatch.setattr(rooms.turn_mode, "can_turn", lambda: False)
    goal = {}
    for x in (728, 752, 776, 800, 824):
        view = make(("首领", 82, 28), ("状态效果", 1811, 244), ("勤见装置", x, 330))
        assert rooms.step(view, "黄金与机械", goal)
    assert inputs.hold.call_args_list == [call("a", .2)] * 4 + [call("w", .5)]
    assert "exit_detour" not in goal
    inputs.turn.assert_not_called()


def test_keyboard_only_search_rechecks_between_steps_and_stops(monkeypatch, inputs):
    monkeypatch.setattr(rooms.turn_mode, "can_turn", lambda: False)
    view = make(("战斗", 90, 30), ("状态效果", 1810, 245))
    goal = {"exit_scan": 0}
    for i in range(8):
        assert rooms.step(view, rooms.SWARM, goal)
        assert inputs.hold.call_count == i + 1
    with pytest.raises(rooms.ExitBlocked):
        rooms.step(view, rooms.SWARM, goal)
    assert inputs.hold.call_args_list[:2] == [call("s", 1.15), call("a", .85)]
    inputs.turn.assert_not_called()
    inputs.turn_left.assert_not_called()


@pytest.mark.parametrize("direction,key", [((-63, 5), "s"), ((55, 12), "w"), ((0, -48), "a"), ((25, 62), "d")])
def test_keyboard_only_uses_minimap_direction(monkeypatch, inputs, direction, key):
    monkeypatch.setattr(rooms.turn_mode, "can_turn", lambda: False)
    monkeypatch.setattr(rooms, "_enemy_direction", lambda *args, **kwargs: direction)
    view = make(("战斗", 90, 30), ("状态效果", 1810, 245))
    goal = {"enemy_scan": 11}
    assert rooms.step(view, "黄金与机械", goal)
    with pytest.raises(rooms.Intervention, match="敌人"):
        rooms.step(view, "黄金与机械", goal)
    assert inputs.mock_calls == [call.hold(key, .65)]
