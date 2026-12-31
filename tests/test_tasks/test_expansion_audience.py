"""寰宇蝗灾装置的视觉检测、镜头校正和交互边界，不连接游戏。"""
from unittest.mock import Mock, call

import pytest
from PIL import Image, ImageDraw

from module.automation.input_base import InputInterrupted
from tasks.weekly.unknowable_ui import Frame, Label
from tools.expansion import actions, audience, flow, rooms
from tools.expansion.goals import GOLD, SWARM


def device(x, height, contrast=True):
    image = Image.new("RGB", (1920, 1080), (35, 35, 35))
    draw = ImageDraw.Draw(image)
    top = 415-height//2
    r = round(.14 * height)
    draw.rectangle((x-r, top, x+r, top+height//2), fill=(140, 140, 140))
    if not contrast:
        draw.rectangle((x-r, top+height//2, x+r, top+height), fill=(140, 140, 140))
    for side in (-1, 1):
        draw.line((x+side*r, top+height//10, x+side*r, top+height*9//10),
                  fill=(110, 80, 205), width=round(height*.08))
    draw.ellipse((x-height//14, top+height*4//5, x+height//14, top+height*19//20),
                 fill=(110, 80, 205))
    return Frame(image)


@pytest.mark.parametrize("x,height", [(240, 78), (960, 132), (1460, 186), (695, 264), (876, 315)])
def test_device_without_text(x, height):
    assert abs(audience.locate(device(x, height)) - x) < 10
    assert audience.locate(device(x, height, contrast=False)) is None


def field(*extra, marker=None, ocr=True):
    image = device(marker, 132).image if marker else Image.new("RGB", (1920, 1080))
    image.paste("white", (1770, 236, 1815, 246))
    labels = [Label("状态效果", (1807, 244)), Label("战斗", (80, 28)), *extra] if ocr else []
    frame = Frame(image, labels)
    frame.battle = frame.target_locked = frame.interaction_ready = False
    return frame


def sealed(view, x, *, upper=True, lower=True):
    draw = ImageDraw.Draw(view.image)
    if upper:
        draw.rectangle((x-7, 363, x+7, 390), fill=(97, 70, 190))
    if lower:
        draw.rectangle((x-7, 395, x+7, 417), fill=(97, 70, 190))
    draw.rectangle((x-34, 389, x+34, 394), fill=(232, 181, 100))
    return view


@pytest.mark.parametrize("gap,expected", [(6, 1004), (8, None)])
def test_distant_seal_split_by_the_bright_pillar(gap, expected):
    view = field()
    draw = ImageDraw.Draw(view.image)
    draw.rectangle((999, 326, 1008, 358), fill=(100, 85, 190))
    draw.rectangle((984, 340, 1023, 342), fill=(232, 181, 100))
    draw.rectangle((1004-gap//2, 340, 1003+gap//2, 342), fill="white")
    assert audience._sealed_device(view) == expected


def test_seal_requires_one_gold_bar_with_violet_on_both_sides():
    assert audience._sealed_device(sealed(field(), 1330)) == 1330
    assert audience._sealed_device(sealed(field(), 1330, upper=False)) is None
    assert audience._sealed_device(sealed(field(), 1330, lower=False)) is None
    assert audience._sealed_device(sealed(sealed(field(), 1330), 354)) is None


@pytest.fixture
def controls(monkeypatch):
    inputs = Mock()
    monkeypatch.setattr(rooms.turn_mode, "can_turn", lambda: True)
    for module, names in ((audience, ("turn", "sleep", "visual_frame", "hold")),
                          (rooms, ("key", "hold", "turn", "turn_left")), (flow, ("key",))):
        for name in names:
            monkeypatch.setattr(module, name, getattr(inputs, name))
    monkeypatch.setattr(audience, "get_control_backend", lambda config: "local")
    monkeypatch.setattr(rooms, "_hotkey", lambda name, default: default)
    monkeypatch.setattr(rooms.ui, "portal_targets", lambda *args, **kwargs: ())
    return inputs


@pytest.mark.parametrize("x,dx", [(120, -240), (443, -217), (760, -84), (1160, 84), (1550, 240)])
def test_turn_from_text_then_recheck_before_moving(x, dx, controls):
    controls.visual_frame.return_value = field(ocr=False)
    assert rooms.step(field(Label("觐见装置", (x, 326))), SWARM, {})
    controls.turn.assert_called_once_with(dx)
    controls.sleep.assert_called_once_with(.12)
    controls.hold.assert_not_called()


def test_elite_device_label_overlapped_by_party_name_only_guides_turn(controls):
    screen = field(Label("勤见装光", (1722, 322)))
    screen.labels = (screen.labels[0], Label("·精英", (73, 28)), screen.labels[2])
    controls.visual_frame.return_value = field(ocr=False)
    assert rooms.step(screen, SWARM, {})
    controls.turn.assert_called_once_with(240)
    controls.hold.assert_not_called()
    controls.key.assert_not_called()


@pytest.mark.parametrize("wall, elite, found", [(True, True, True), (False, True, False), (True, False, False)])
def test_backlit_elite_device_needs_warm_wall_and_room(controls, wall, elite, found):
    screen = field()
    if elite:
        screen.labels = (screen.labels[0], Label("·精英", (73, 28)))
    draw = ImageDraw.Draw(screen.image)
    if wall:
        draw.rectangle((1240, 275, 1490, 525), fill=(202, 148, 95))
    draw.rectangle((1347, 351, 1383, 415), fill=(145, 130, 146))
    draw.rectangle((1347, 416, 1383, 487), fill=(45, 29, 47))
    for x in (1347, 1383):
        draw.line((x, 360, x, 472), fill=(159, 109, 178), width=11)
    draw.ellipse((1356, 457, 1374, 480), fill=(90, 60, 145))
    assert audience.locate(screen) is None
    marker = audience.navigator(screen, "f").target(screen)
    if found:
        assert abs(marker - 1365) < 8
    else:
        assert marker is None
    controls.key.assert_not_called()


@pytest.mark.parametrize("sign", [-1, 1])
def test_turn_adapts_to_measured_displacement_without_exceeding_cap(sign, controls, monkeypatch):
    # 实机从 1296 转到 1164，余下的 204 像素可在一次校正内消除。
    controls.visual_frame.return_value = field(ocr=False)
    monkeypatch.setattr(audience, "locate", Mock(side_effect=[960 + 204*sign, None]))
    audience.navigator(field(), "f").approach(960 + 336*sign)
    assert controls.turn.call_args_list == [call(141*sign), call(179*sign)]
    controls.hold.assert_not_called()


def test_turn_is_bounded_on_tiny_change_and_stops_without_improvement(controls, monkeypatch):
    controls.visual_frame.return_value = field(ocr=False)
    monkeypatch.setattr(audience, "locate", Mock(side_effect=[1429, 1429]))
    audience.navigator(field(), "f").approach(1430)
    assert controls.turn.call_args_list == [call(197), call(240)]
    controls.hold.assert_not_called()


@pytest.mark.parametrize("backend,x,second", [
    ("local", 716, -188), ("cloud", 716, -102), ("local", 518, -186), ("local", 1170, 88),
])
def test_turn_uses_next_ocr_after_losing_silhouette(controls, monkeypatch, backend, x, second):
    # 第二位面玄鹿战后，亮色背景上只有完整帧能读出装置名称。
    monkeypatch.setattr(audience, "get_control_backend", lambda config: backend)
    controls.visual_frame.return_value = field(ocr=False)
    goal = {}
    for pos in (518, x):
        assert rooms.step(field(Label("觐见装置", (pos, 326))), SWARM, goal)
    assert controls.turn.call_args_list == [call(-186), call(second)]
    controls.hold.assert_not_called()


def test_turn_measurement_expires_after_missing_marker_or_prompt(controls):
    controls.visual_frame.return_value = field(ocr=False)
    for interruption in (field(), field(Label("F", (1096, 613)), Label("事件", (1270, 613)))):
        goal = {}
        assert rooms.step(field(Label("觐见装置", (518, 326))), SWARM, goal)
        assert rooms.step(interruption, SWARM, goal)
        assert "exit_turn" not in goal
        assert rooms.step(field(Label("觐见装置", (716, 326))), SWARM, goal)
        controls.turn.assert_called_with(-102)


def test_visual_approach_stops_at_prompt_and_waits_for_ocr(controls):
    near = field(ocr=False)
    near.interaction_ready = True
    controls.visual_frame.side_effect = [field(marker=1120, ocr=False), field(marker=960, ocr=False),
                                        field(marker=966, ocr=False), near]
    goal = {}
    assert rooms.step(field(marker=1470), SWARM, goal)
    assert controls.turn.call_args_list == [call(214), call(67)]
    assert controls.hold.call_args_list == [call("w", .15), call("w", .45)]
    assert goal["exit_refresh"]
    controls.key.assert_not_called()
    assert rooms.step(field(Label("F", (1096, 613)), Label("勤见装置", (1270, 613))), SWARM, goal)
    controls.key.assert_called_once_with("f")


@pytest.mark.parametrize("name,x", [("觐见装置", 903), ("勤见装置", 1018)])
def test_centered_name_survives_occlusion_and_rechecks_each_step(name, x, controls):
    goal = {}
    # 角色挡住柱身后，视觉帧不再能定位。完整帧仍能读到名称。
    controls.visual_frame.return_value = field(ocr=False)
    assert rooms.step(field(marker=960), SWARM, goal)
    assert rooms.step(field(Label(name, (x, 327))), SWARM, goal)
    assert controls.hold.call_args_list == [call("w", .15), call("w", .5)]
    assert controls.visual_frame.call_count == 1
    assert goal["exit_refresh"]
    controls.key.assert_not_called()
    assert rooms.step(field(Label("F", (1096, 613)), Label(name, (1270, 613))), SWARM, goal)
    assert controls.hold.call_count == 2
    controls.key.assert_called_once_with("f")


def test_centered_name_failed_step_stops(controls):
    controls.hold.return_value = False
    with pytest.raises(actions.Intervention, match="前进"):
        rooms.step(field(Label("觐见装置", (960, 326))), SWARM, {})
    controls.hold.assert_called_once_with("w", .5)
    controls.key.assert_not_called()


def test_recentered_device_does_not_detour_based_on_old_offsets(controls):
    controls.visual_frame.return_value = field(ocr=False)
    goal = {}
    for x in (785, 919, 912, 904, 893):
        assert rooms.step(field(Label("觐见装置", (x, 325))), SWARM, goal)
    assert controls.hold.call_args_list == [call("w", .5)] * 3
    assert controls.turn.call_args_list == [call(-74), call(-28)]
    assert "exit_detour" not in goal


@pytest.mark.parametrize("name", ["勤见装置", "觀见装置"])
def test_blank_ignores_event_box_on_visible_device_and_scans_after_wall(controls, monkeypatch, name):
    monkeypatch.setattr(rooms, "_event_x", Mock(side_effect=[816, None, None]))
    room = field(Label(name, (804, 334)))
    room.labels = (Label("空白", (80, 28)), room.labels[0], room.labels[-1])
    controls.visual_frame.return_value = field(ocr=False)
    assert rooms.step(room, SWARM, {})
    controls.turn.assert_called_once_with(-66)
    controls.hold.assert_not_called()
    corner = field()
    corner.labels = room.labels[:2]
    corner.image.paste("white", (450, 340, 1350, 685))
    goal = {}
    assert rooms.step(corner, SWARM, goal)
    assert rooms.step(corner, SWARM, goal)
    assert controls.hold.call_args_list == [call("w", .65), call("s", .85)]
    assert goal["exit_scan"] == 0
    controls.key.assert_not_called()


@pytest.mark.parametrize("room,after,pattern,expected", [
    ("·首领", True, "stripes", True),
    ("首领", False, "stripes", False),
    ("精英", True, "stripes", False),
    ("首领", True, "solid", False),
    ("首领", True, "side", False),
])
def test_back_down_mine_slope_only_once_after_boss(controls, room, after, pattern, expected):
    view = field()
    view.labels = (view.labels[0], Label(room, (80, 28)))
    for x in range(315, 750 if pattern == "side" else 1600, 36):
        view.image.paste("#f1b365", (x, 146, x+(36 if pattern == "solid" else 6), 600))
    nav = Mock()
    nav.scan.return_value = 4
    goal = {"exit_after_battle": after}
    assert rooms._search_exit(view, goal, nav=nav)
    if expected:
        assert goal["exit_scan"] == 0
        assert rooms._search_exit(view, goal, nav=nav)
        nav.scan.assert_called_once_with(4)
        controls.hold.assert_called_once_with("s", 4.1)
    else:
        controls.hold.assert_called_once_with("w", .65)
    controls.key.assert_not_called()


@pytest.mark.parametrize("mode", [GOLD, SWARM])
def test_locked_after_battle_backs_down_mine_slope_without_turning(controls, monkeypatch, mode):
    monkeypatch.setattr(rooms.turn_mode, "can_turn", lambda: False)
    battle = field()
    battle.battle = True
    goal = {}
    assert rooms.step(battle, mode, goal)
    view = field()
    view.labels = (view.labels[0], Label("首领", (82, 28)))
    for x in range(315, 1600, 36):
        view.image.paste("#f1b365", (x, 146, x+6, 600))
    assert rooms.step(view, mode, goal)
    assert rooms.step(view, mode, goal)
    assert controls.mock_calls == [call.hold("s", 4.1), call.hold("s", 1.15)]


@pytest.mark.parametrize("after_battle", [True, False])
def test_event_fence_after_fight_returns_to_open_ground_before_scan(controls, monkeypatch, after_battle):
    monkeypatch.setattr(rooms, "_event_x", Mock(return_value=None))
    view = field()
    view.labels = (view.labels[0], Label("·事件", (80, 28)))
    view.image.paste("white", (450, 340, 1350, 685))
    goal = {"exit_after_battle": after_battle}
    assert rooms.step(view, SWARM, goal)
    assert rooms.step(view, SWARM, goal)
    assert controls.hold.call_args_list == [call("w", .65), call("s", 1.85 if after_battle else .85)]
    assert (goal.get("exit_scan") == 0) == after_battle
    controls.key.assert_not_called()


def test_blank_after_combat_follows_device_instead_of_fence(controls, monkeypatch):
    frame = field()
    frame.battle = True
    goal = {}
    assert rooms.step(frame, SWARM, goal)
    event = Mock(return_value=1641)
    monkeypatch.setattr(rooms, "_event_x", event)
    view = field()
    view.labels = (view.labels[0], Label("空白", (80, 28)), Label("觐见装置", (1014, 319)))
    for _ in range(2):
        assert rooms.step(view, SWARM, goal)
    event.assert_not_called()
    assert controls.hold.call_args_list == [call("w", .5)] * 2
    # 下一间也可能是空白区，真正的事件画框仍要优先。
    assert rooms.step(view, SWARM, {})
    controls.hold.assert_called_with("d", .4)
    controls.key.assert_not_called()


@pytest.mark.parametrize("name,x", [("觐见装置", 1740), ("规见装置", 1880)])
def test_reward_recognizes_marker_at_right_edge_only_for_steering(controls, monkeypatch, name, x):
    monkeypatch.setattr(rooms, "_event_x", lambda f: None)
    view = field()
    view.labels = (view.labels[0], Label("·奖励", (72, 28)), Label(name, (x, 301)))
    controls.visual_frame.return_value = field(ocr=False)
    assert rooms.step(view, SWARM, {})
    controls.turn.assert_called_once_with(240)
    controls.key.assert_not_called()
    controls.hold.assert_not_called()


def test_reward_dark_gate_does_not_interrupt_exit_scan(controls, monkeypatch):
    from module.automation import auto

    model = Mock()
    model.get_inputs.return_value = [Mock()]
    model.run.return_value = [[None]]
    monkeypatch.setattr(auto, "_get_yolo_session", lambda path: model)
    monkeypatch.setattr(auto, "_resolve_yolo_input_size", lambda session: 640)
    monkeypatch.setattr(auto, "_yolo_preprocess", lambda *args: (None, 1))
    boxes = [("event", .32, 1124, 6, 1523, 646)]
    monkeypatch.setattr(auto, "_yolo_postprocess", lambda *args: boxes)
    view = field()
    view.labels = (view.labels[0], Label("·奖励", (72, 28)))
    controls.visual_frame.return_value = field(ocr=False)
    goal = {"exit_scan": 4}
    assert rooms.step(view, SWARM, goal)
    assert goal["exit_scan"] == 8
    controls.hold.assert_not_called()
    controls.key.assert_not_called()
    # 另一侧真的有画框，分数更低也不能漏掉。
    boxes.append(("event", .30, 120, 100, 480, 600))
    lit = field()
    lit.labels = view.labels
    lit.image.paste((134, 95, 193), (205, 225, 400, 480))
    assert rooms.step(lit, SWARM, goal)
    controls.hold.assert_called_once_with("a", .4)
    assert "exit_scan" not in goal


def test_only_successful_event_input_requests_new_sweep(controls):
    view = field(Label("F", (1092, 614)), Label("事件", (1239, 613)))
    goal = {}
    controls.key.return_value = False
    assert not rooms.step(view, SWARM, goal)
    assert "exit_sweep" not in goal
    controls.key.return_value = True
    assert rooms.step(view, SWARM, goal)
    assert goal["exit_sweep"] == 0
    controls.turn.assert_not_called()


@pytest.mark.parametrize("reason", ["battle", "target_locked", "hud", "lost", "off_center"])
def test_stop_walking_on_changed_scene(reason, controls):
    after = field(marker={"lost": None, "off_center": 1120}.get(reason, 960), ocr=False)
    if reason == "hud":
        after.image.paste("black", (1765, 231, 1855, 256))
    elif reason in ("battle", "target_locked"):
        setattr(after, reason, True)
    controls.visual_frame.return_value = after
    assert rooms.step(field(marker=960), SWARM, {})
    controls.hold.assert_called_once_with("w", .15)
    controls.key.assert_not_called()


def test_walk_is_bounded_and_failed_input_stops(controls, monkeypatch):
    controls.visual_frame.return_value = field(ocr=False)
    monkeypatch.setattr(audience, "locate", lambda frame: 960)
    nav = audience.navigator(field(), "f")
    nav.approach(960)
    assert controls.hold.call_args_list == [call("w", .15)] + [call("w", .45)] * 3
    controls.hold.return_value = controls.turn.return_value = False
    with pytest.raises(actions.Intervention, match="前进"):
        nav.approach(960)
    with pytest.raises(actions.Intervention, match="转向"):
        nav.scan(4)
    assert controls.visual_frame.call_count == 4


def test_cloud_keeps_short_steps_and_waits_for_each_frame(controls, monkeypatch):
    monkeypatch.setattr(audience, "get_control_backend", lambda config: "cloud")
    controls.visual_frame.return_value = field(marker=960, ocr=False)
    audience.navigator(field(), "f").approach(960)
    assert controls.hold.call_args_list == [call("w", .15)] * 10
    assert controls.sleep.call_args_list == [call(.2)] * 10
    assert controls.visual_frame.call_count == 10


def test_after_battle_scan_stops_at_device(controls):
    battle = field()
    battle.battle = True
    goal = {}
    assert rooms.step(battle, SWARM, goal)
    controls.visual_frame.side_effect = [field(ocr=False), field(marker=1200, ocr=False)]
    assert rooms.step(field(), SWARM, goal)
    assert controls.turn.call_args_list == [call(-240)] * 2
    controls.hold.assert_not_called()
    controls.key.assert_not_called()
    controls.visual_frame.side_effect = [field(ocr=False)]
    assert rooms.step(field(marker=1200), SWARM, goal)
    assert "exit_sweep" not in goal
    controls.turn.assert_called_with(101)


def test_combat_scan_uses_sealed_device_only_for_direction(controls):
    view = sealed(field(), 1330)
    assert audience.locate(view) is None
    controls.visual_frame.side_effect = [sealed(field(ocr=False), 1330), field(ocr=False)]
    goal = {"exit_sweep": 0}
    assert rooms.step(field(), SWARM, goal)
    assert goal["exit_sweep"] == 1
    assert rooms.step(view, SWARM, goal)
    assert controls.turn.call_args_list == [call(-240), call(155)]
    controls.hold.assert_not_called()
    controls.key.assert_not_called()


def test_seal_does_not_override_enemy_or_apply_to_events(controls, monkeypatch):
    event = sealed(field(), 1330)
    event.labels = (Label("事件", (80, 28)), Label("状态效果", (1807, 244)))
    assert audience.navigator(event, "f").target(event) is None
    monkeypatch.setattr(rooms, "_enemy_direction", lambda frame, **kwargs: (0, 50))
    assert rooms.step(sealed(field(), 1330), SWARM, {})
    controls.hold.assert_called_once_with("d", .85)
    controls.turn.assert_not_called()
    controls.key.assert_not_called()


def test_scan_budget_keeps_ocr_fallback(controls, monkeypatch):
    controls.visual_frame.return_value = field(ocr=False)
    monkeypatch.setattr(audience, "locate", lambda frame: None)
    goal = {"exit_scan": 0}
    for count in (4, 8, 12, 14):
        assert rooms.step(field(), SWARM, goal)
        assert controls.turn.call_count == count
    with pytest.raises(rooms.ExitBlocked):
        rooms.step(field(), SWARM, goal)


@pytest.mark.parametrize("other", ["下载装置", "复活装置", "沉浸奖励", "紧锁", "购买", "其他选项", None])
def test_no_swarm_shortcut_around_interaction_checks(controls, other):
    extra = [Label("觐见装置", (720, 336)), Label("勤见装置", (1270, 613))]
    if other:
        extra += [Label("F", (1096, 613)), Label(other, (1270, 673))]
    flow.step(field(*extra), SWARM, {})
    controls.key.assert_not_called()


def test_fast_path_skips_gold_and_enemy(controls, monkeypatch):
    assert rooms.step(field(marker=1480), GOLD, {})
    monkeypatch.setattr(rooms, "_enemy_direction", lambda frame, **kwargs: (-40, 50))
    assert rooms.step(field(marker=1480), SWARM, {"exit_sweep": 0})
    controls.turn.assert_not_called()
    controls.visual_frame.assert_not_called()


def test_visual_capture_never_reads_ocr_or_reuses_failed_capture(monkeypatch):
    auto = Mock(screenshot=field().image)
    monkeypatch.setattr(actions, "auto", auto)
    monkeypatch.setattr(actions, "check", Mock())
    monkeypatch.setattr(Frame, "read", Mock(side_effect=AssertionError))
    assert not actions.visual_frame().ocr_read
    auto.take_screenshot.return_value = False
    with pytest.raises(actions.Intervention, match="无法获取"):
        actions.visual_frame()


@pytest.mark.parametrize("mode", [SWARM, GOLD])
def test_locked_device_approach_needs_new_frame_for_every_step(monkeypatch, controls, mode):
    monkeypatch.setattr(rooms.turn_mode, "can_turn", lambda: False)
    goal = {"exit_sweep": 0}
    assert rooms.step(field(marker=1440), mode, goal)
    assert rooms.step(field(Label("觐见装置", (510, 326))), mode, goal)
    assert rooms.step(field(marker=961), mode, goal)
    assert controls.mock_calls == [call.hold("d", .4), call.hold("a", .4), call.hold("w", .5)]


def test_lock_during_scan_rechecks_before_next_turn(monkeypatch, controls):
    handler = Mock(is_background=True)
    monkeypatch.setattr(actions, "auto", Mock(input_handler=handler))
    monkeypatch.setattr(actions, "check", Mock())
    monkeypatch.setattr(audience, "turn", actions.turn)

    def screen_changed():
        monkeypatch.setattr(rooms.turn_mode, "can_turn", lambda: False)
        return field(ocr=False)

    controls.visual_frame.side_effect = screen_changed
    goal = {"exit_sweep": 0}
    assert not rooms.step(field(), SWARM, goal)
    handler.mouse_move_relative.assert_called_once_with(-240, 0)
    controls.hold.assert_not_called()
    assert goal["exit_refresh"]
    assert rooms.step(field(marker=470), SWARM, goal)
    controls.hold.assert_called_once_with("a", .4)


def test_locked_foreground_does_not_switch_or_send_keys(monkeypatch):
    auto = Mock()
    auto.input_handler.is_background = False
    monkeypatch.setattr(actions, "auto", auto)
    monkeypatch.setattr(actions, "check", Mock())
    monkeypatch.setattr(rooms.turn_mode, "can_turn", lambda: False)
    game = Mock()
    monkeypatch.setattr("module.game.get_game_controller", game)
    with pytest.raises(actions.Intervention, match="未启用后台"):
        actions.turn(-120)
    with pytest.raises(actions.Intervention, match="未启用后台"):
        actions.hold("a", .5)
    game.assert_not_called()
    assert not auto.mock_calls


@pytest.mark.parametrize("message", ["操作被停止", "无法安全切换游戏到前台，转视角已取消"])
def test_unrelated_input_interruption_is_preserved(monkeypatch, controls, message):
    handler = Mock(is_background=True)
    handler.mouse_move_relative.side_effect = InputInterrupted(message)
    monkeypatch.setattr(actions, "auto", Mock(input_handler=handler))
    monkeypatch.setattr(actions, "check", Mock())
    monkeypatch.setattr(audience, "turn", actions.turn)
    with pytest.raises(InputInterrupted, match=message):
        rooms.step(field(), SWARM, {"exit_sweep": 0})
    controls.hold.assert_not_called()


def test_focus_rejected_while_locking_only_rechecks_scene(monkeypatch, controls):
    def lock_desktop(*args):
        monkeypatch.setattr(rooms.turn_mode, "can_turn", lambda: False)
        raise InputInterrupted("无法安全切换游戏到前台，转视角已取消")

    handler = Mock(is_background=True)
    handler.mouse_move_relative.side_effect = lock_desktop
    monkeypatch.setattr(actions, "auto", Mock(input_handler=handler))
    monkeypatch.setattr(actions, "check", Mock())
    monkeypatch.setattr(audience, "turn", actions.turn)
    goal = {}
    assert not rooms.step(field(marker=1400), SWARM, goal)
    controls.hold.assert_not_called()
    assert rooms.step(field(marker=490), SWARM, goal)
    controls.hold.assert_called_once_with("a", .4)
    monkeypatch.setattr(rooms.turn_mode, "can_turn", lambda: True)
    handler.mouse_move_relative.side_effect = None
    controls.visual_frame.return_value = field(ocr=False)
    assert rooms.step(field(marker=1440), SWARM, goal)
    assert handler.mouse_move_relative.call_count == 2
