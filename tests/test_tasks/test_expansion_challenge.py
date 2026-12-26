"""回放难题等级的 OCR、红色按钮和点击回执，测试中不接触游戏。"""

import pytest
from PIL import Image, ImageDraw

from tasks.weekly.unknowable_ui import Frame, Label
from tools.expansion import challenge
from tools.expansion.goals import GOLD, SWARM


@pytest.fixture
def clicks(monkeypatch):
    points = []
    monkeypatch.setattr(challenge, "click", lambda *p: points.append(p))
    return points


def panel(attrs, extra, *, total=None, mode=GOLD, difficulty="Ⅴ", enabled=(True, True), rows=()):
    labels = [(mode, 164, 80), ("难度" + difficulty, 1522, 132), ("下载初始角色", 1541, 950),
              ("难题等级" + (str(attrs + extra) if total is None else total), 701, 154),
              (f"属性难题+{attrs}", 404, 244), (f"追加难题+{extra}", 406, 508), *rows]
    image = Image.new("RGB", (1920, 1080))
    draw = ImageDraw.Draw(image)
    for i, y in enumerate((358, 742)):
        color = (215, 51, 52) if enabled[i] else (94, 94, 94)
        draw.line((251, y, 271, y), fill=color, width=4)
        draw.line((827, y, 847, y), fill=color, width=4)
        draw.line((837, y - 10, 837, y + 10), fill=color, width=4)
    return Frame(image, (Label(t, (x, y)) for t, x, y in labels))


def test_increment_to_twelve_checks_every_receipt(clicks):
    goal = {"challenge": 12}
    for level in range(13):
        current = panel((level + 1) // 2, level // 2)
        assert challenge.select_challenge(current, goal) is (level != 12)
        assert len(clicks) == min(level + 1, 12)
    assert [p[0] for p in clicks] == [837] * 12
    assert "_challenge_pending" not in goal


def test_decrement_uses_available_button_then_waits(clicks):
    goal = {"challenge": 10}
    frame = panel(6, 6, enabled=(False, True))
    assert challenge.select_challenge(frame, goal)
    assert challenge.select_challenge(frame, goal)
    assert len(clicks) == 1 and clicks[0][0] == 261 and abs(clicks[0][1] - 742) <= 1
    assert challenge.select_challenge(panel(6, 5), goal)
    assert len(clicks) == 2 and abs(clicks[1][1] - 358) <= 1
    assert not challenge.select_challenge(panel(5, 5), goal)


def test_hidden_total_and_split_ocr(clicks):
    assert not challenge.select_challenge(panel(4, 4, total=""), {"challenge": 8})
    frame = panel(6, 5, total="", rows=(("11", 788, 155),))
    assert not challenge.select_challenge(frame, {"challenge": 11})
    assert not clicks


@pytest.mark.parametrize("params", [
    {"mode": SWARM}, {"difficulty": "Ⅳ"}, {"total": "7"}, {"enabled": (False, False)},
    {"rows": (("难题等级11", 713, 167),)}, {"rows": (("未解锁", 521, 445),)},
    {"rows": (("是否覆盖存档", 916, 440),)}, {"rows": (("奖励一览", 151, 53),)},
])
def test_uncertain_or_other_page_never_clicks(params, clicks):
    with pytest.raises(challenge.Intervention):
        challenge.select_challenge(panel(4, 4, **params), {"challenge": 9})
    assert not clicks


def test_stale_frame_does_not_repeat_click(clicks):
    frame = panel(2, 2)
    goal = {"challenge": 5}
    for _ in range(4):
        assert challenge.select_challenge(frame, goal)
    with pytest.raises(challenge.Intervention, match="未确认"):
        challenge.select_challenge(frame, goal)
    assert len(clicks) == 1


def test_changed_wrong_row_even_when_total_matches(clicks):
    goal = {"challenge": 9}
    assert challenge.select_challenge(panel(4, 4), goal)
    with pytest.raises(challenge.Intervention, match="未确认"):
        challenge.select_challenge(panel(4, 5), goal)
    assert len(clicks) == 1
