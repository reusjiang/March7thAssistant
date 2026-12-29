"""只使用构造的队伍栏和角色重置页，不连接游戏。"""
from unittest.mock import Mock, call

import pytest
from PIL import Image

from tasks.weekly.unknowable_ui import Frame, Label
from tools.expansion import flow, revival, rooms
from tools.expansion.actions import Intervention
from tools.expansion.goals import GOLD, SWARM, Ledger


def hud(*extra, down=(4,), kind="休整", red=False):
    image = Image.new("RGB", (1920, 1080), (36, 40, 44))
    labels = [(kind, 80, 28), ("状态效果", 1811, 244), *extra]
    for slot, y in enumerate((340, 434, 527, 621), 1):
        labels.append(("队员" + str(slot), 1750, y-20))
        image.paste((70, 82, 108) if slot in down else "white", (1789, y-55, 1816, y-11))
        if slot not in down:
            image.paste("black", (1665, y-2, 1771, y-1))
            if red:
                image.paste((216, 48, 12), (1667, y-1, 1668, y+2))
            else:
                image.paste((186, 253, 254), (1667, y-1, 1771, y+2))
    return Frame(image, [Label(s, (x, y)) for s, x, y in labels])


def panel(*extra, balance=455, price=0, count=1, level=80):
    labels = [(SWARM, 145, 52), ("角色重置", 152, 80), ("角色重置", 1315, 137),
              ("使用宇宙碎片重置内存", 1560, 225), ("队伍|选择无法战斗的角色", 1456, 325),
              (str(balance), 1745, 65), (f"×{price}", 1270, 984), ("重置", 1616, 984), *extra]
    labels.extend((f"等级{level}", 1270 + 130*i, 465) for i in range(count))
    return Frame(Image.new("RGB", (1920, 1080)), [Label(s, (x, y)) for s, x, y in labels])


@pytest.fixture
def inputs(monkeypatch):
    io = Mock()
    for module in (rooms, revival, flow):
        for name in ("key", "click", "observe", "sleep"):
            monkeypatch.setattr(module, name, getattr(io, name))
    monkeypatch.setattr(rooms, "hold", io.hold)
    monkeypatch.setattr(rooms, "_hotkey", lambda name, default: default)
    monkeypatch.setattr(flow, "check", io.check)
    return io


PROMPT = (("F", 1090, 613), ("复活装置", 1266, 613))


@pytest.mark.parametrize("down", [(), (1,), (2,), (3,), (4,), (1, 3), (2, 3, 4)])
def test_fallen_slots_ignore_even_one_pixel_of_red_hp(down):
    assert revival.fallen_slots(hud(down=down, red=True)) == down


def test_missing_name_gray_transition_or_ambiguous_bar_cannot_confirm_death():
    view = hud()
    view.labels = view.labels[:-1]
    assert revival.fallen_slots(view) is None
    view = hud()
    view.image.paste("black", (1789, 566, 1825, 610))
    assert revival.fallen_slots(view) is None
    view = hud()
    view.image.paste("black", (1665, 619, 1771, 620))
    assert revival.fallen_slots(view) is None
    assert revival.fallen_slots(hud(down=(1, 2, 3, 4))) is None


@pytest.mark.parametrize("kind", ["休整", "交易"])
@pytest.mark.parametrize("shopping", [True, False])
def test_seek_revival_before_shop_and_interact_only_once(inputs, kind, shopping):
    goal = {"shop_enabled": shopping}
    far = hud(("复活装置", 654, 312), ("下载装置", 1457, 318), kind=kind)
    assert rooms.step(far, SWARM, goal)
    inputs.hold.assert_not_called()
    assert rooms.step(far, SWARM, goal)
    inputs.hold.assert_called_once_with("a", .4)
    assert rooms.step(hud(("复活装置", 838, 331), kind=kind), SWARM, goal)
    inputs.hold.assert_called_with("w", .5)
    assert rooms.step(hud(*PROMPT, kind=kind), SWARM, goal)
    assert goal.pop("revive_requested") == (4,)
    assert rooms.step(hud(*PROMPT, kind=kind), SWARM, goal)
    inputs.hold.assert_called_with("d", 1.05)
    inputs.key.assert_called_once_with("f")
    assert "shop_steps" not in goal


@pytest.mark.parametrize("target", ["已毁的信用点帝国", "保留宇宙碎片到首领区域"])
def test_preserve_fragments_task_skips_revival(inputs, target):
    goal = {"target": target}
    for _ in range(2):
        rooms.step(hud(*PROMPT), SWARM, goal)
    assert "revive_requested" not in goal
    inputs.key.assert_not_called()


@pytest.mark.parametrize("extra", [("下载装置", 1266, 672), ("沉浸奖励", 1266, 672),
                                   ("黑塔", 1266, 672), ("紧锁", 1270, 555),
                                   ("等级90", 961, 76), ("星琼", 1463, 720)])
def test_ambiguous_prompt_or_locked_target_never_interacts(inputs, extra):
    goal = {"shop_enabled": True}
    for _ in range(2):
        rooms.step(hud(*PROMPT, extra), SWARM, goal)
    inputs.key.assert_not_called()


def test_must_recheck_same_fallen_slots_and_room(inputs):
    goal = {}
    for view in (hud(*PROMPT), hud(*PROMPT, down=(2,)), hud(*PROMPT, down=()), hud(*PROMPT, down=(2,))):
        rooms.step(view, SWARM, goal)
    for _ in range(2):
        rooms.step(hud(*PROMPT), GOLD, {})
        rooms.step(hud(*PROMPT, kind="战斗"), SWARM, {})
    inputs.key.assert_not_called()


def test_abandon_blocked_revival_then_visit_shop(inputs):
    goal = {"shop_enabled": True}
    for _ in range(10):
        assert rooms.step(hud(("复活装置", 654, 312)), SWARM, goal)
    assert rooms.step(hud(("F", 1090, 613), ("黑塔", 1266, 613)), SWARM, goal)
    assert inputs.hold.call_count == 9
    inputs.key.assert_called_once_with("f")
    assert goal["merchant"] == "黑塔"


def test_single_payment_rechecks_selection_balance_and_restored_slot(inputs):
    selected = panel(price=80)
    after = hud(down=())
    inputs.observe.side_effect = [selected, selected, selected, panel(count=0, balance=375), after]
    assert revival.use(panel(), (4,), inputs.guard) is after
    assert inputs.click.call_args_list == [call(1270, 410), call(1616, 984)]
    assert inputs.guard.call_count == 6
    inputs.key.assert_called_once_with("esc")


def test_autoselected_card_and_automatic_return_to_field(inputs):
    after = hud(down=())
    inputs.observe.side_effect = [panel(price=80), after]
    assert revival.use(panel(price=80), (4,), inputs.guard) is after
    inputs.click.assert_called_once_with(1616, 984)
    inputs.key.assert_not_called()


def test_two_fallen_require_independent_receipts(inputs):
    first = panel(count=2, price=80)
    second = panel(balance=375, price=80)
    after = hud(down=())
    inputs.observe.side_effect = [first, first, panel(balance=375), second, second, after]
    assert revival.use(panel(count=2), (2, 4), inputs.guard) is after
    assert inputs.click.call_args_list == [call(1270, 410), call(1616, 984)] * 2


@pytest.mark.parametrize("args", [dict(price=160), dict(balance=79), dict(count=0), dict(count=2)])
def test_unexpected_cost_missing_card_or_insufficient_funds_skip(inputs, args):
    field = hud()
    inputs.observe.return_value = field
    assert revival.use(panel(**args), (4,), inputs.guard) is field
    inputs.click.assert_not_called()
    inputs.key.assert_called_once_with("esc")


@pytest.mark.parametrize("changes", [dict(price=0), dict(price=80, balance=400), dict(price=80, level=60)])
def test_changed_selection_cannot_pay(inputs, changes):
    inputs.observe.side_effect = [panel(price=80), panel(**changes), hud()]
    revival.use(panel(), (4,), inputs.guard)
    inputs.click.assert_called_once_with(1270, 410)


def test_ambiguous_result_does_not_retry_or_pay_for_next_character(inputs):
    selected = panel(count=2, price=80)
    inputs.observe.side_effect = [selected, selected] + [panel(count=2, balance=375)] * 5 + [hud()]
    revival.use(panel(count=2), (2, 4), inputs.guard)
    assert inputs.click.call_args_list == [call(1270, 410), call(1616, 984)]


def test_global_reset_guard_still_stops_confirmation(inputs):
    ledger = Mock()
    ledger.account_matches.return_value = True
    dialog = panel(("是否重置", 960, 520), ("确认", 1270, 685), price=80)
    inputs.observe.side_effect = [panel(price=80), dialog]
    with pytest.raises(Intervention, match="保留画面"):
        revival.use(panel(), (4,), lambda frame: flow._guard(frame, SWARM, ledger))
    inputs.click.assert_called_once_with(1270, 410)
    inputs.key.assert_not_called()


def test_revival_isolated_from_shopping_and_cleared_by_board(inputs, monkeypatch, tmp_path):
    ledger = Ledger(tmp_path, "123456789", SWARM)
    ledger.swarm_level = 5
    near = hud(*PROMPT)
    recovered = hud(*PROMPT, down=())
    merchant = hud(("F", 1090, 613), ("黑塔", 1266, 613), down=())
    board = Frame(near.image, [Label("选择移动目标", (950, 135))])
    home = Frame(near.image, [Label(SWARM, (155, 50)), Label("开始探索", (960, 810)),
                              Label("玩法奖励", (128, 990))])
    monkeypatch.setattr(flow, "_resume", lambda *args: near)
    monkeypatch.setattr(flow.rewards, "audit", lambda *args: home)
    monkeypatch.setattr(ledger, "complete", lambda: True)
    monkeypatch.setattr(flow.board, "step", lambda frame, *_: frame is board)
    selected = panel(price=80)
    inputs.observe.side_effect = [near, panel(), selected, selected, recovered, merchant,
                                  board, near, near, panel(balance=79), near, home]
    assert flow.explore(SWARM, ledger)
    assert inputs.key.call_args_list == [call("f"), call("f"), call("f"), call("esc")]
    assert inputs.click.call_args_list == [call(1270, 410), call(1616, 984)]
    assert ledger.data["runs"] == 0


def test_unrecognized_or_unrequested_panel_has_no_side_effects(inputs):
    assert not flow.step(panel(price=80), SWARM, {})
    unknown = panel(("确认", 1270, 685), price=80)
    inputs.observe.return_value = unknown
    with pytest.raises(Intervention, match="无法核实"):
        revival.use(unknown, (4,), inputs.guard)
    inputs.click.assert_not_called()
    inputs.key.assert_not_called()
