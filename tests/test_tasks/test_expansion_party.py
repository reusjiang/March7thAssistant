"""下载队伍和场内复核。用生成的随机头像测试，不写入实际玩家目录。"""
from unittest.mock import Mock, call

import numpy as np
import pytest
from PIL import Image

from tasks.weekly.unknowable_ui import Frame, Label
from tools.expansion import flow, party
from tools.expansion.actions import Intervention
from tools.expansion.goals import Ledger, SWARM


@pytest.fixture
def player(tmp_path, monkeypatch):
    ledger = Ledger(tmp_path, "123456789", SWARM)
    ledger.file.parent.mkdir()
    ledger.party = ("爻光", "绯英", "真珠", "星神★阿哈")
    generator = np.random.default_rng(1234)
    for member in ledger.party:
        for category, size in (("team", 58), ("roster", 90)):
            pixels = generator.integers(0, 256, (size, size, 3), dtype=np.uint8)
            Image.fromarray(pixels).save(ledger.file.with_name(f"{category}-{member}.png"))
    controls = Mock()
    for name in ("click", "drag", "observe", "sleep"):
        monkeypatch.setattr(party, name, getattr(controls, name))
    return ledger, controls


def download(ledger, members, roster=(), extra=()):
    labels = (Label(SWARM, (144, 52)), Label("下载初始角色", (178, 80)), Label("下载角色", (664, 761)),
              Label("启动「模拟宇宙」", (1618, 983)), *extra)
    image = Image.new("RGB", (1920, 1080))
    for x, member in zip(party.SLOTS, members):
        with Image.open(ledger.file.with_name(f"team-{ledger.party[member]}.png")) as portrait:
            image.paste(portrait, (x-29, 805))
    for i, member in enumerate(roster):
        with Image.open(ledger.file.with_name(f"roster-{ledger.party[member]}.png")) as portrait:
            image.paste(portrait, (109 + 134*i, 135))
    return Frame(image, labels)


def test_fill_empty_slots_and_scroll_to_last_member(player):
    ledger, controls = player
    first = [download(ledger, range(i), (1, 0, 2)) for i in range(4)]
    last = download(ledger, range(4))
    controls.observe.side_effect = [*first[1:], first[-1], download(ledger, range(3), (1, 3)), last]
    assert flow._check_party(first[0], ledger) is last
    assert controls.click.call_args_list == [call(288, 180), call(154, 180), call(422, 180), call(288, 180)]
    assert controls.drag.call_count == 2
    assert flow._check_party(last, ledger) is last
    assert controls.click.call_count == 4


@pytest.mark.parametrize("extra", [
    (Label("UID:987654321", (98, 1053)),), (Label("取消", (680, 620)),),
])
def test_unexpected_page_or_account_stops_before_selection(player, extra):
    ledger, controls = player
    with pytest.raises(Intervention):
        party.prepare(download(ledger, (), (0,), extra), ledger)
    controls.click.assert_not_called()
    controls.drag.assert_not_called()


def test_unknown_or_ambiguous_portrait_never_starts(player):
    ledger, controls = player
    with pytest.raises(Intervention, match="位置"):
        flow._check_party(download(ledger, (0, 1, 3, 2)), ledger)
    with pytest.raises(Intervention, match="多个"):
        flow._check_party(download(ledger, (0, 1), (2, 2)), ledger)
    controls.click.assert_not_called()
    controls.drag.assert_not_called()


def test_no_retry_on_unchanged_slot(player):
    ledger, controls = player
    view = download(ledger, (0, 1), (2,))
    controls.observe.return_value = view
    with pytest.raises(Intervention, match="真珠"):
        party.prepare(view, ledger)
    controls.click.assert_called_once_with(154, 180)


def test_missing_character_stops_at_end_of_roster(player):
    ledger, controls = player
    view = download(ledger, (0, 1, 2), (1,))
    controls.observe.return_value = view
    with pytest.raises(Intervention, match="星神★阿哈"):
        party.prepare(view, ledger)
    controls.click.assert_not_called()
    assert controls.drag.call_count == 2


@pytest.mark.parametrize("text,expected", [("爻光", True), ("光", True), ("其他", False), ("", False)])
def test_missing_first_label_requires_local_ocr(player, monkeypatch, text, expected):
    ledger, _ = player
    view = Frame(Image.new("RGB", (1920, 1080)), (Label("绯英", (1754, 414)), Label("真珠", (1754, 508)),
                                                  Label("星神★阿哈", (1725, 601))))
    local = Mock(return_value=[(None, (text, .98))])
    monkeypatch.setattr("module.ocr.ocr.recognize_multi_lines", local)
    assert flow._party_matches(view, ledger.party) is expected
    local.assert_called_once()
