"""寰宇蝗灾装置的视觉检测、镜头校正和交互边界，不连接游戏。"""
from unittest.mock import Mock, call

import pytest
from PIL import Image, ImageDraw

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


@pytest.fixture
def controls(monkeypatch):
    inputs = Mock()
    for module, names in ((audience, ("turn", "sleep", "visual_frame", "hold")),
                          (rooms, ("key", "hold", "turn_left")), (flow, ("key",))):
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


def test_visual_approach_stops_at_prompt_and_waits_for_ocr(controls):
    near = field(ocr=False)
    near.interaction_ready = True
    controls.visual_frame.side_effect = [field(marker=1120, ocr=False), field(marker=960, ocr=False),
                                        field(marker=966, ocr=False), near]
    goal = {}
    assert rooms.step(field(marker=1470), SWARM, goal)
    assert controls.turn.call_args_list == [call(214), call(67)]
    assert controls.hold.call_args_list == [call("w", .15)] * 2
    assert goal["exit_refresh"]
    controls.key.assert_not_called()
    assert rooms.step(field(Label("F", (1096, 613)), Label("勤见装置", (1270, 613))), SWARM, goal)
    controls.key.assert_called_once_with("f")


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
    assert controls.hold.call_args_list == [call("w", .15)] * 10
    controls.hold.return_value = controls.turn.return_value = False
    with pytest.raises(actions.Intervention, match="前进"):
        nav.approach(960)
    with pytest.raises(actions.Intervention, match="转向"):
        nav.scan(4)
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
    monkeypatch.setattr(rooms, "_enemy_direction", lambda frame: (-40, 50))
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
