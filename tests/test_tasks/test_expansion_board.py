"""只构造棋盘控件，避免测试依赖账号、游戏或在线素材。"""

from unittest.mock import patch

import pytest
from PIL import Image, ImageDraw

from tasks.weekly.unknowable_ui import Frame, Label
from tools.expansion import board


def frame(*labels):
    return Frame(Image.new("RGB", (1920, 1080)), [Label(s, (x, y)) for s, x, y in labels])


def tile(draw, x, y, color):
    points = [(x, y-45), (x+39, y-22), (x+39, y+22), (x, y+45), (x-39, y+22), (x-39, y-22)]
    draw.line([*points, points[0]], color, width=3)


def test_move_requires_current_tile_and_only_uses_highlighted_targets():
    screen = frame(("选择移动目标", 950, 95), ("倒计时", 495, 120), ("当前所在区域", 1585, 887))
    draw = ImageDraw.Draw(screen.image)
    tile(draw, 1232, 407, "#eee3ff")
    tile(draw, 1327, 407, "#513e95")
    with patch.object(board, "click", return_value=True) as click:
        assert not board.step(screen, board.GOLD, {})
        click.assert_not_called()
        tile(draw, 1137, 407, "#ffce8a")
        assert board.step(Frame(screen.image, screen.labels), board.GOLD, {})
        click.assert_called_once_with(1232, 407)


def test_moves_to_recommended_cognition_when_current_marker_outside_band():
    screen = frame(("选择移动目标", 950, 95), ("倒计时", 495, 120))
    draw = ImageDraw.Draw(screen.image)
    tile(draw, 1137, 407, "#ffce8a")
    tile(draw, 1232, 407, "#eee3ff")
    tile(draw, 1184, 325, "#eee3ff")
    draw.ellipse((1165, 306, 1203, 344), fill="#82f6d1")
    draw.rectangle((1055, 166, 1108, 199), fill="#43bfa5")
    draw.rectangle((820, 201, 1046, 210), fill="#adff98")
    with patch.object(board, "click", return_value=True) as click:
        assert board.step(screen, board.GOLD, {"target": "自我认知"})
        click.assert_called_once_with(1184, 325)


@pytest.mark.parametrize("mode,target,kind,first", [
    (board.SWARM, "扑满信标", "", (987, 546)),
    (board.SWARM, "扑满信标", "冒险", (1044, 448)),
    (board.SWARM, "收集图鉴", "", (1044, 448)),
    (board.GOLD, "扑满信标", "", (1044, 448)),
])
def test_trotter_preview_only_for_swarm_beacon_goal(mode, target, kind, first, monkeypatch):
    screen = frame(("选择移动目标", 884, 144), ("倒计时", 485, 174), ("当前所在区域", 1585, 887))
    screen.image.paste(Image.fromarray(board._trotter_icons()[1]), (1007, 551))
    monkeypatch.setattr(board, "_cells", lambda _: ((930, 449), [(987, 546), (1044, 448)]))
    monkeypatch.setattr(board, "_kind", lambda _, x, y: kind if x == 987 else "虫群")
    with patch.object(board, "click", return_value=True) as click:
        assert board.step(screen, mode, {"target": target})
        click.assert_called_once_with(*first)


def test_camera_preview_and_other_modes_do_not_move():
    preview = frame(("地图", 210, 100), ("倒计时", 500, 200), ("当前选中", 1264, 860))
    entered = frame(("进入位面", 960, 876), ("疑问", 467, 487))
    with patch.object(board, "click", return_value=True) as click:
        assert not board.step(preview, board.GOLD, {})
        assert not board.step(entered, "不可知域", {})
        click.assert_not_called()
        assert board.step(entered, board.GOLD, {})
        click.assert_called_once_with(960, 876)


@pytest.mark.parametrize("mode, target, wanted", [
    (board.SWARM, "阅读星球的赎罪史", (987, 546)),
    (board.GOLD, "阅读星球的赎罪史", (1044, 448)),
    (board.SWARM, "事件图鉴", (1044, 448)),
])
def test_combat_streak_distinguishes_swarm_event(mode, target, wanted, monkeypatch):
    screen = frame(("选择移动目标", 884, 144), ("倒计时", 485, 174), ("当前所在区域", 1585, 887))
    draw = ImageDraw.Draw(screen.image)
    draw.ellipse((970, 525, 1004, 558), fill="#ce77ff")
    draw.arc((1030, 426, 1058, 451), 174, 450, fill="#ce77ff", width=6)
    draw.rectangle((1041, 451, 1047, 458), fill="#ce77ff")
    monkeypatch.setattr(board, "_cells", lambda _: ((930, 449), [(987, 546), (1044, 448)]))
    monkeypatch.setattr(board, "_kind", lambda *_: "虫群")
    with patch.object(board, "click", return_value=True) as click:
        assert board.step(screen, mode, {"target": target})
        click.assert_called_once_with(*wanted)


def test_combat_streak_recognizes_elite_but_not_solid_white_marker():
    screen = frame()
    draw = ImageDraw.Draw(screen.image)
    draw.line((948, 479, 972, 521), fill="white", width=10)
    draw.line((972, 479, 948, 521), fill="white", width=10)
    draw.rectangle((1100, 476, 1148, 524), fill="white")
    assert board._combat_tile(screen, (960, 500), "")
    assert not board._combat_tile(screen, (1124, 500), "")


def test_streak_looks_ahead_without_clicking_distant_tiles(monkeypatch):
    screen = movement(("当前所在区域", 1650, 905))
    current = (1158, 448)
    above, below = (1215, 349), (1215, 547)
    battles = {above, below, (1329, 547), (1386, 646)}
    monkeypatch.setattr(board, "_cells", lambda _: (current, [above, below]))
    monkeypatch.setattr(board, "_kind", lambda _, x, y: "战斗" if (x, y) in battles else "事件")
    with patch.object(board, "click", return_value=True) as click:
        assert board.step(screen, board.SWARM, {"target": "阅读星球的赎罪史"})
        click.assert_called_once_with(*below)


@pytest.mark.parametrize("mode,target,wanted", [
    (board.SWARM, "寻找扑满信标", (1100, 351)),
    (board.SWARM, "前往交易区域", (1100, 351)),
    (board.SWARM, "收集图鉴", (1100, 546)),
    (board.GOLD, "寻找扑满信标", (1100, 546)),
])
def test_event_fork_looks_ahead_to_target_without_clicking_distant_cell(monkeypatch, mode, target, wanted):
    screen = movement(("当前所在区域", 1650, 905))
    above, below = (1100, 351), (1100, 546)
    tiles = {above: "事件", below: "事件", (1157, 252): "战斗", (1214, 351): "交易", (1214, 546): "冒险"}
    monkeypatch.setattr(board, "_cells", lambda _: ((1044, 449), [above, below]))
    monkeypatch.setattr(board, "_kind", lambda _, x, y: tiles.get((x, y), ""))
    monkeypatch.setattr(board, "_trotter", lambda _, pt: "祝福扑满" if pt == (1157, 252) else "")
    with patch.object(board, "click", return_value=True) as click:
        assert board.step(screen, mode, {"target": target})
        click.assert_called_once_with(*wanted)


def test_movement_confirmation_requires_selection_in_move_phase():
    labels = [("扰动等级", 492, 120), ("确认移动", 1632, 982)]
    with patch.object(board, "click", return_value=True) as click:
        assert not board.step(frame(*labels), board.SWARM, {})
        labels.append(("选择移动目标", 950, 94))
        assert not board.step(frame(*labels, ("当前所在区域", 1585, 887)), board.SWARM, {})
        assert not board.step(frame(*labels), board.SWARM, {})
        assert not board.step(frame(*labels, ("未知", 1600, 905)), board.SWARM, {})
        click.assert_not_called()
        assert board.step(frame(*labels, ("事件（选择）", 1600, 905)), board.SWARM, {})
        click.assert_called_once_with(1632, 982)


def movement(*labels):
    return frame(("选择移动目标", 884, 144), ("倒计时", 485, 174), ("当前选中", 1620, 878), *labels)


@pytest.mark.parametrize("previous,expected", [
    ("奇物扑满", (987, 546)),
    ("祝福扑满", (1044, 448)),
])
def test_prefer_other_trotter_in_same_plane(monkeypatch, previous, expected):
    goal = {"target": "优先不同类型的扑满区域"}
    preview = movement((f"战斗·虫群（{previous}）", 1650, 905), ("确认移动", 1686, 984))
    screen = movement(("当前所在区域", 1650, 905))
    mask = Image.fromarray(board._trotter_icons()[1])
    for x, y, color in [(987, 546, "#67eaff"), (1044, 448, "#ffe9aa")]:
        screen.image.paste(color, (x+19, y+5, x+47, y+33), mask)
    monkeypatch.setattr(board, "_cells", lambda _: ((930, 449), [(987, 546), (1044, 448)]))
    monkeypatch.setattr(board, "_kind", lambda *_: "战斗")
    with patch.object(board, "click", return_value=False) as click:
        assert not board.step(preview, board.SWARM, goal)
        assert "_last_trotter" not in goal
        click.return_value = True
        assert board.step(preview, board.SWARM, goal)
        assert board.step(screen, board.SWARM, goal)
        click.assert_called_with(*expected)
        assert board.step(frame(("进入位面", 960, 876)), board.SWARM, goal)
        assert board.step(screen, board.SWARM, goal)
        click.assert_called_with(1044, 448)


@pytest.mark.parametrize("mode", [board.GOLD, board.SWARM])
def test_adventure_is_filtered_even_for_a_matching_goal(mode):
    view = movement(("当前所在区域", 1650, 905))
    draw = ImageDraw.Draw(view.image)
    tile(draw, 1137, 407, "#ffce8a")
    tile(draw, 1232, 407, "#eee3ff")
    # 金色手柄轮廓，区别于上下都有横条的奖励宝箱。
    draw.ellipse((1211, 396, 1253, 418), fill="#f3deab")
    assert board._kind(view, 1232, 407) == "冒险"
    goal = {"target": "进入冒险区域"}
    with patch.object(board, "click", return_value=True) as click:
        for _ in range(2):
            assert not board.step(view, mode, goal)
        with pytest.raises(board.Intervention, match="绕开冒险区"):
            board.step(view, mode, goal)
        click.assert_not_called()
        tile(draw, 1184, 325, "#eee3ff")
        assert board.step(Frame(view.image, view.labels), mode, goal)
        click.assert_called_once_with(1184, 325)


def test_misclassified_adventure_reselects_only_original_reachable_choices():
    initial = movement(("当前所在区域", 1650, 905))
    draw = ImageDraw.Draw(initial.image)
    tile(draw, 1137, 407, "#ffce8a")
    tile(draw, 1232, 407, "#eee3ff")
    tile(draw, 1184, 325, "#eee3ff")
    preview = movement(("冒险（双倍）", 1600, 905), ("确认移动", 1686, 984))
    draw = ImageDraw.Draw(preview.image)
    tile(draw, 1232, 407, "#ffce8a")
    tile(draw, 1137, 407, "#eee3ff")
    tile(draw, 1184, 325, "#eee3ff")
    tile(draw, 1327, 407, "#eee3ff")
    goal = {}
    with patch.object(board, "click", return_value=True) as click:
        assert board.step(initial, board.GOLD, goal)
        click.assert_called_once_with(1232, 407)
        assert board.step(preview, board.GOLD, goal)
        click.assert_called_with(1184, 325)
        safe = movement(("战斗·虫群", 1600, 905), ("确认移动", 1686, 984), ("生成冒险区域", 687, 590))
        assert board.step(safe, board.GOLD, goal)
        click.assert_called_with(1686, 984)
        assert "_alternatives" not in goal


@pytest.mark.parametrize("text", ["冒险", "区域-冒险", "当前选中冒险", "冒险（选择）", "冒險"])
def test_preselected_adventure_is_not_confirmed(text):
    preview = movement((text, 1600, 905), ("确认移动", 1686, 984))
    with patch.object(board, "click") as click:
        assert not board.step(preview, board.SWARM, {})
        click.assert_not_called()


def test_dice_that_move_to_adventure_are_blocked_but_conversions_are_allowed():
    dice = frame(("快速投掷", 1764, 100), ("立即前往1个【冒险】区域", 1465, 502), ("确认效果", 1636, 978))
    selection = [("选择生效目标", 884, 144), ("倒计时", 485, 174), ("当前选中", 1620, 878),
                 ("冒险", 1600, 905), ("确认目标", 1686, 984)]
    with patch.object(board, "click", return_value=True) as click:
        with pytest.raises(board.Intervention, match="冒险"):
            board.step(dice, board.SWARM, {})
        with pytest.raises(board.Intervention, match="冒险"):
            board.step(frame(*selection, ("选择1个区域并移动至该区域", 650, 550)), board.GOLD, {})
        click.assert_not_called()
        assert board.step(frame(*selection, ("选择1个区域转为空白", 650, 550)), board.GOLD, {})
        click.assert_called_once_with(1686, 984)


def test_cognition_preview_selects_negative_then_confirms():
    labels = [("认知值提高20点", 1500, 348), ("认知值降低20点", 1500, 650)]
    screen = frame(*labels)
    draw = ImageDraw.Draw(screen.image)
    draw.rectangle((570, 786, 624, 817), fill="#43bfa5")
    draw.rectangle((410, 820, 547, 830), fill="#adff98")
    with patch.object(board, "click", return_value=True) as click:
        assert not board.step(screen, board.SWARM, {})
        assert board.step(screen, board.GOLD, {})
        click.assert_called_once_with(1500, 650)
        screen = frame(*labels, ("确认", 1700, 725))
        draw = ImageDraw.Draw(screen.image)
        draw.rectangle((442, 786, 496, 817), fill="#adff98")
        draw.rectangle((410, 820, 547, 830), fill="#adff98")
        assert board.step(screen, board.GOLD, {})
        click.assert_called_with(1700, 725)


def test_reward_chest_and_boss_background_tolerate_center_offsets():
    screen = frame()
    draw = ImageDraw.Draw(screen.image)
    draw.rectangle((1180, 480, 1220, 490), fill="#f3deab")
    draw.rectangle((1180, 504, 1220, 516), fill="#f3deab")
    draw.rectangle((1310, 470, 1370, 530), fill="#512336")
    draw.polygon([(1340, 478), (1352, 502), (1340, 520), (1328, 502)], fill="white")
    for delta in (-3, 0, 3):
        assert board._kind(screen, 1200, 500+delta) == "奖励"
        assert board._kind(screen, 1340+delta, 500) == "首领"


def test_adventure_thumbsticks_are_not_a_chest_seam():
    screen = frame()
    draw = ImageDraw.Draw(screen.image)
    draw.rounded_rectangle((1178, 484, 1222, 516), radius=6, fill="#f3deab")
    for x in (1188, 1212):
        draw.ellipse((x-5, 493, x+5, 505), fill="black")
    assert board._kind(screen, 1200, 500) == "冒险"


def test_shop_is_preferred_only_for_specific_goals():
    def score(point, target, enabled=False):
        return board._score(None, point, {"target": target, "shop_enabled": enabled}, None)

    event, shop = (1044, 425), (1100, 522)
    with patch.object(board, "_kind", side_effect=lambda _, x, y: "交易" if x == 1100 else "事件"):
        assert score(event, "首通") > score(shop, "首通")
        assert score(event, "首通", True) > score(shop, "首通", True)
        assert score(shop, "首通", True) == score(shop, "首通")
        assert score(event, "进入交易区域") < score(shop, "进入交易区域")


def test_dice_effect_needs_explicit_prompt_and_selected_region_before_confirmation():
    labels = [("选择效果目标", 884, 144), ("倒计时", 485, 174), ("选择1个战斗区域", 645, 559)]
    screen = frame(*labels, ("当前选中", 1620, 878), ("当前所在区域", 1650, 905))
    draw = ImageDraw.Draw(screen.image)
    tile(draw, 1137, 407, "#ffce8a")
    tile(draw, 1232, 407, "#eee3ff")
    tile(draw, 1327, 407, "#513e95")
    with patch.object(board, "click", return_value=True) as click:
        assert not board.step(frame(*labels, ("确认效果", 1686, 983)), board.GOLD, {})
        assert not board.step(Frame(screen.image, screen.labels[1:]), board.GOLD, {})
        assert not board.step(Frame(screen.image, screen.labels + (Label("已结算", (652, 516)),)), board.GOLD, {})
        click.assert_not_called()
        assert board.step(screen, board.GOLD, {})
        click.assert_called_once_with(1232, 407)
        selected = frame(*labels, ("当前选中", 1620, 878), ("战斗", 1600, 905), ("确认效果", 1686, 983))
        assert board.step(selected, board.GOLD, {})
        click.assert_called_with(1686, 983)


NO_EFFECT_TARGET = (
    ("倒计时", 485, 174), ("选择生效目标", 884, 144), ("生效中", 653, 516),
    ("没有符合条件的目标", 1660, 906), ("放弃", 1622, 984), ("+10", 1805, 984),
)


@pytest.mark.parametrize("mode", [board.GOLD, board.SWARM])
def test_skip_dice_effect_for_fragments_when_no_target_exists(mode):
    with patch.object(board, "click", return_value=True) as click:
        assert board.step(frame(*NO_EFFECT_TARGET), mode, {})
        click.assert_called_once_with(1622, 984)


@pytest.mark.parametrize("missing", [text for text, _, _ in NO_EFFECT_TARGET])
def test_skip_dice_effect_requires_all_evidence(missing):
    view = frame(*(label for label in NO_EFFECT_TARGET if label[0] != missing))
    with patch.object(board, "click") as click:
        assert not board.step(view, board.GOLD, {})
        click.assert_not_called()


@pytest.mark.parametrize("warning", ["是否放弃本次探索", "结束并结算", "退出模拟宇宙"])
def test_skip_dice_effect_never_clicks_through_exit_prompts(warning):
    view = frame(*NO_EFFECT_TARGET, (warning, 960, 520))
    with patch.object(board, "click") as click:
        assert not board.step(view, board.GOLD, {})
        click.assert_not_called()


def test_skip_dice_effect_requires_bonus_beside_button():
    view = frame(*NO_EFFECT_TARGET[:-1], ("+10", 660, 555))
    with patch.object(board, "click") as click:
        assert not board.step(view, board.GOLD, {})
        click.assert_not_called()


def test_dice_result_uses_current_effect_without_reroll():
    labels = [("快速投掷", 1764, 100), ("作弊", 1295, 779), ("重投", 1629, 778), ("确认效果", 1636, 978)]
    with patch.object(board, "click", return_value=True) as click:
        assert not board.step(frame(*labels[1:]), board.GOLD, {})
        assert not board.step(frame(*labels, ("是否覆盖存档", 960, 510)), board.GOLD, {})
        assert board.step(frame(*labels), board.GOLD, {})
        click.assert_called_once_with(1636, 978)


def test_boss_cards_and_separate_confirmation():
    labels = [("首领区域", 860, 144), ("虚卒·践踏者（错误）", 1210, 239), ("等级81", 930, 488),
              ("外宇宙之炎(错误）", 1204, 562), ("等级81", 930, 812)]
    prompt = ("请选择首领", 1687, 979)
    goal = {}
    with patch.object(board, "click", return_value=True) as click:
        assert not board.step(frame(*labels[:3], prompt), board.SWARM, goal)
        assert not board.step(frame(*labels[1:], prompt), board.GOLD, goal)
        assert not board.step(frame(*labels, prompt, ("取消", 720, 723)), board.GOLD, goal)
        assert not board.step(frame(*labels), board.GOLD, goal)
        click.assert_not_called()
        assert board.step(frame(*labels, prompt), board.GOLD, goal)
        click.assert_called_once_with(1210, 239)
        assert board.step(frame(*labels, prompt, ("未击败", 1294, 698)), board.GOLD, goal)
        click.assert_called_with(1204, 562)
        assert board.step(frame(*labels, ("确认选择", 1686, 980)), board.GOLD, goal)
        click.assert_called_with(1686, 980)
        assert board.step(frame(("进入下一位面", 960, 878)), board.GOLD, goal)
        click.assert_called_with(960, 878)


def test_preview_does_not_oscillate_after_crossing_a_narrow_cognition_target():
    labels = [("「认知值」+20", 1500, 348), ("「认知值」-20", 1500, 650)]
    goal = {}
    with patch.object(board, "click", return_value=True) as click:
        assert not board.step(frame(*labels), board.GOLD, goal)
        click.assert_not_called()
        with patch.object(board, "_recommendation", side_effect=[-1, 1]):
            assert board.step(frame(*labels), board.GOLD, goal)
            click.assert_called_once_with(1500, 650)
            assert board.step(frame(*labels, ("确定", 1700, 725)), board.GOLD, goal)
            click.assert_called_with(1700, 725)
        assert "cognition_choice" not in goal


def test_barber_event_uses_effect_instead_of_title_and_corrects_wrong_preview():
    labels = [("调整「自我认知」－了解提升『智力』的法则", 1586, 405), ("自我认知提升20。", 1454, 447),
              ("调整「自我认知」－了解提升『魅力』的法则", 1586, 584), ("自我认知降低20。", 1454, 626)]
    goal = {}
    with patch.object(board, "click", return_value=True) as click:
        for marker, button, target in ((803, 498, (1454, 626)), (574, 685, (1704, 685))):
            screen = frame(*labels, ("确定", 1704, button))
            draw = ImageDraw.Draw(screen.image)
            draw.rectangle((marker-27, 840, marker+27, 871), fill="#43bfa5")
            draw.rectangle((439, 875, 629, 883), fill="#adff98")
            assert board.step(screen, board.GOLD, goal)
            click.assert_called_with(*target)


def test_cyan_targets_on_destroy_effect():
    view = frame(("选择生效目标", 884, 144), ("倒计时", 485, 174), ("选择1个【战斗】或【精英】", 632, 558),
                 ("当前所在区域", 1650, 905), ("确认目标", 1686, 984))
    draw = ImageDraw.Draw(view.image)
    tile(draw, 1271, 425, "#ffce8a")
    tile(draw, 1328, 717, "#51eaff")
    with patch.object(board, "click", return_value=True) as click:
        assert board.step(view, board.GOLD, {})
        click.assert_called_once_with(1328, 717)


def test_teal_cognition_with_no_recommendation_guarded_by_segments():
    labels = [("自我认知提升20。", 1454, 447), ("自我认知降低20。", 1454, 626)]
    view = frame(*labels)
    draw = ImageDraw.Draw(view.image)
    draw.rectangle((664, 840, 718, 872), fill="#43bfa5")
    with patch.object(board, "click", return_value=True) as click:
        goal = {}
        assert not board.step(view, board.GOLD, goal)
        click.assert_not_called()
        for left in (440, 535, 664, 776):
            draw.rectangle((left, 875, left+40, 883), fill="#43bfa5")
        assert board.step(Frame(view.image, view.labels), board.GOLD, goal)
        click.assert_called_once_with(1454, 447)
        confirm = Frame(view.image, (*view.labels, Label("确定", (1704, 498))))
        assert board.step(confirm, board.GOLD, goal)
        click.assert_called_with(1704, 498)
