"""模拟宇宙总图鉴及礼盒操作的离线回放。"""

from unittest.mock import Mock, call

import pytest
from PIL import Image, ImageDraw

from tasks.weekly.unknowable_ui import Frame, Label
from tools.expansion import catalog
from tools.expansion.actions import Intervention
from tools.expansion.goals import GOLD, SECTIONS, SWARM, Ledger


def view(*rows):
    return Frame(Image.new("RGB", (1920, 1080)), [Label(text, (x, y)) for text, x, y in rows])


def overview(*rows):
    return view(("模拟宇宙图鉴", 874, 212), ("祝福", 747, 338), ("事件", 1402, 337), ("奇物", 758, 658),
                ("159/232", 781, 374), ("49/96", 1424, 374), ("79/112", 786, 700), ("8/14", 254, 888), *rows)


@pytest.fixture
def ledger(tmp_path):
    return Ledger(tmp_path, "123456789", GOLD)


@pytest.fixture
def controls(monkeypatch):
    inputs = Mock()
    for name in ("click", "key", "observe", "sleep"):
        monkeypatch.setattr(catalog, name, getattr(inputs, name))
    return inputs


def test_reads_card_counters_but_not_aeons_or_receipts(ledger):
    catalog.read_counts(overview(), ledger)
    assert ledger.data["counts"] == {
        "祝福图鉴": [159, 232, False], "事件图鉴": [49, 96, False], "奇物图鉴": [79, 112, False],
    }
    catalog.read_counts(overview(("96/96", 1402, 375)), ledger)
    assert ledger.data["counts"]["事件图鉴"] == [49, 96, False]
    assert not ledger.complete()


@pytest.mark.parametrize("mode", [GOLD, SWARM])
def test_mode_receipts_complete_without_other_expansions(tmp_path, mode):
    current = Ledger(tmp_path, "123456789", mode)
    for section in SECTIONS[mode]:
        current._record(section, [10, 10, True])
    current._record("事件图鉴", [49, 96, False])
    current._record("奇物图鉴", [79, 112, False])
    current.data["catalog"]["事件图鉴"] = {mode+"事件": [20, 20, True]}
    current.data["catalog"]["奇物图鉴"] = {f"「{mode}」的奇物": [17, 17, True]}
    current._save()
    assert Ledger(tmp_path, current.uid, mode).complete()
    assert not Ledger(tmp_path, "987654321", mode).complete()
    current.data["catalog"]["奇物图鉴"][f"「{mode}」的奇物"][-1] = False
    assert not current.complete()
    assert "奇物图鉴（本玩法） 17/17 待核对领奖" in current.summary()


@pytest.mark.parametrize("title,entry", [
    ("寰宇蝗灾事件", [12, 12, True]),
    ("黄金与机械奇物", [12, 12, True]),
    ("黄金与机械事件", [11, 12, True]),
    ("黄金与机械事件", [12, 12, False]),
    ("黄金与机械事件", [12, 12]),
    ("黄金与机械事件", [12, 12, "已领取"]),
    ("黄金与机械事件", [1, 1, True]),
    ("黄金与机械事件", [50, 50, True]),
])
def test_mode_tab_needs_complete_consistent_receipt(ledger, title, entry):
    ledger._record("事件图鉴", [49, 96, False])
    ledger.data["catalog"]["事件图鉴"] = {title: entry}
    assert not ledger._claimed("事件图鉴")


def test_conflicting_tab_records_override_stale_claim(ledger):
    ledger._record("事件图鉴", [96, 96, True])
    ledger.data["catalog"]["事件图鉴"] = {"黄金与机械事件": [20, 20, True], "黄金与机械的事件": [20, 20, False]}
    assert not ledger._claimed("事件图鉴")
    assert "分栏进度待核实" in ledger.summary()


def test_detail_global_count_is_independent_from_active_path():
    page = view(("模拟宇宙", 142, 52), ("祝福", 128, 80), ("已解锁", 1610, 64),
                ("159/232", 1750, 64), ("「存护」的祝福[19/26]", 202, 226))
    assert catalog._detail(page, "祝福图鉴") == (159, 232)
    assert catalog._detail(page, "事件图鉴") is None
    assert catalog._detail(view(("祝福", 128, 80), ("已解锁159/232", 1704, 64)), "祝福图鉴") is None


def test_navigation_ignores_loading_and_closes_each_verified_page_once(controls, ledger):
    start = overview()
    device = view(("扩展装置", 150, 52), ("图鉴", 630, 999))
    pages = []
    for name, count in (("祝福", "159/232"), ("事件", "49/96"), ("奇物", "79/112")):
        pages.extend((view(), view(("模拟宇宙", 142, 52), (name, 128, 80), ("已解锁"+count, 1704, 64)), start))
    controls.observe.side_effect = [*pages, device]
    assert catalog.audit(start, ledger) is device
    assert controls.click.call_args_list == [call(747, 338), call(1402, 337), call(758, 658)]
    assert controls.key.call_args_list == [call("esc")] * 4


def test_wrong_uid_in_overview_does_not_enter_cards(controls, ledger):
    with pytest.raises(Intervention, match="账号"):
        catalog.audit(overview(("UID:987654321", 96, 1052)), ledger)
    controls.click.assert_not_called()
    assert not ledger.data["counts"]


def test_wrong_detail_never_triggers_escape_or_another_click(controls, ledger):
    controls.observe.return_value = view(("差分宇宙", 140, 52), ("祝福", 129, 80), ("已解锁232/232", 1704, 64))
    with pytest.raises(Intervention):
        catalog.audit(overview(), ledger)
    controls.click.assert_called_once_with(747, 338)
    controls.key.assert_not_called()
    assert ledger.data["counts"]["祝福图鉴"] == [159, 232, False]


def test_white_circle_is_insufficient_without_gift_icon():
    page = view()
    ImageDraw.Draw(page.image).ellipse((1332, 202, 1380, 250), fill="white")
    assert catalog._gift(page, "祝福图鉴") is None
    icon = Image.open("./assets/images/share/reward/quest/gift.png").convert("RGB").resize((28, 28))
    page.image.paste(icon, (1342, 212))
    assert catalog._gift(Frame(page.image), "祝福图鉴") == (1356, 226)


def event_page(index, description, kind="事件"):
    x0, y, step, count = (137, 144, 100, "49/96") if kind == "事件" else (98, 168, 120, "79/112")
    point = (262, 204) if kind == "事件" else (226, 226)
    page = view(("模拟宇宙", 142, 52), (kind, 128, 80), (description, *point), ("已解锁"+count, 1720, 64))
    draw = ImageDraw.Draw(page.image)
    for i in range(5):
        x = x0+step*i
        draw.rectangle((x-10, y-10, x+10, y+10), fill="gray")
        if i == index:
            draw.rectangle((x-49, y+20, x+49, y+22), fill="white")
    return page


def test_tab_click_interrupted_rechecks_before_retry(ledger, controls):
    initial = event_page(0, "全部事件[49/96]")
    swarm = event_page(2, "寰宇蝗灾事件[10/20]")
    gold = event_page(3, "黄金与机械事件[15/30]")
    controls.click.side_effect = [False, True, True]
    controls.observe.side_effect = [initial, swarm, gold]
    catalog._visit_tabs(initial, "事件图鉴", ledger)
    assert controls.click.call_args_list == [call(337, 144), call(337, 144), call(437, 144)]


def test_only_logs_confirmed_target_mode_tabs(ledger, controls):
    all_events = event_page(0, "全部事件[49/96]")
    swarm = event_page(2, "寰宇蝗灾事件[10/20]")
    gold = event_page(3, "黄金与机械事件[15/30]")
    controls.observe.side_effect = [all_events, swarm, gold]
    catalog._visit_tabs(all_events, "事件图鉴", ledger)
    assert controls.click.call_args_list == [call(337, 144), call(437, 144)]
    assert ledger.data["catalog"]["事件图鉴"] == {"黄金与机械事件": [15, 30, False]}


@pytest.mark.parametrize("mode,kind,description,counts", [
    (SWARM, "事件", "··模拟宇宙：寰宇蝗灾【39/75]", (39, 75)),
    (GOLD, "奇物", "··模拟宇宙：黄金与机械[55/80]", (55, 80)),
])
def test_mode_label_without_kind_uses_verified_detail_page(tmp_path, controls, mode, kind, description, counts):
    current = Ledger(tmp_path, "123456789", mode)
    name = kind+"图鉴"
    index = 2 if mode == SWARM else 3
    controls.observe.side_effect = [event_page(i, description if i == index else "其他[4/5]", kind)
                                    for i in (2, 3)]
    catalog._visit_tabs(event_page(0, "全部[49/96]", kind), name, current)
    assert current.data["catalog"][name] == {f"模拟宇宙:{mode}{kind}": [*counts, False]}
    assert current._catalog_tab(name) == (*counts, False)


@pytest.mark.parametrize("title", ["模拟宇宙：寰宇蝗灾", "黄金与机械奇物", "全部黄金与机械事件", "黄金与机械与其他事件"])
def test_rejects_wrong_or_mixed_mode_titles(ledger, controls, title):
    controls.observe.side_effect = [event_page(i, title+"[12/20]") for i in (2, 3)]
    catalog._visit_tabs(event_page(0, "全部事件[49/96]"), "事件图鉴", ledger)
    assert not ledger.data["catalog"]["事件图鉴"]


def test_no_repeat_on_unconfirmed_tab_change(ledger, controls):
    page = event_page(0, "全部事件[49/96]")
    controls.observe.return_value = page
    with pytest.raises(Intervention):
        catalog._visit_tabs(page, "事件图鉴", ledger)
    controls.click.assert_called_once_with(337, 144)


def test_new_gift_rechecks_previous_receipt_but_not_whole_category(ledger, controls):
    title = "黄金与机械事件"
    page = event_page(3, title+"[15/30]")
    draw = ImageDraw.Draw(page.image)
    draw.ellipse((510, 181, 558, 229), fill="white")
    icon = Image.open("./assets/images/share/reward/quest/gift.png").convert("RGB").resize((28, 28))
    page.image.paste(icon, (520, 191))
    draw.ellipse((548, 179, 559, 190), fill="red")
    ledger.data["catalog"] = {"事件图鉴": {title: [15, 30, True]}}
    panel = view(("收集奖励", 545, 220), ("领取", 1430, 462))
    single = view(("收集奖励", 545, 220), ("已领取", 1430, 462))
    swarm = event_page(2, "寰宇蝗灾事件[10/20]")
    controls.observe.side_effect = [swarm, page, panel, panel, single, page]
    catalog._visit_tabs(event_page(0, "全部事件[49/96]"), "事件图鉴", ledger)
    assert controls.click.call_args_list == [call(337, 144), call(437, 144), call(534, 205), call(1430, 462)]
    assert ledger.data["catalog"]["事件图鉴"][title] == [15, 30, False]
    assert not ledger._claimed("事件图鉴")


def test_claim_rechecks_position_and_distinguishes_item_from_total(ledger, controls):
    panel = view(("收集奖励", 545, 220), ("领取", 1430, 462))
    obtained = view(("获得物品", 960, 258), ("点击空白处关闭", 960, 890))
    single = view(("收集奖励", 545, 220), ("已领取", 1430, 462))
    controls.observe.side_effect = [panel, obtained, single]
    assert not catalog._claim(panel, ledger)
    assert controls.click.call_args_list == [call(1430, 462), call(960, 890)]
    assert catalog._claim(view(("收集奖励", 545, 220), ("全部已领取", 1430, 865)), ledger)


@pytest.mark.parametrize("first,second", [("领取.", "领取"), ("领取", "领取。"), ("领取.", "领取.")])
def test_claim_accepts_only_trailing_dot_in_confirmed_panel(ledger, controls, first, second):
    title = ("记忆收集奖励", 545, 220)
    controls.observe.side_effect = [view(title, (second, 1419, 372)), view(title, ("已领取.", 1419, 372))]
    assert not catalog._claim(view(title, (first, 1419, 372)), ledger)
    controls.click.assert_called_once_with(1419, 372)


@pytest.mark.parametrize("label", ["已领取", "已领取.", "未领取.", "领取..", "领取奖励", "可领取"])
def test_does_not_claim_similar_labels(ledger, controls, label):
    assert not catalog._claim(view(("收集奖励", 545, 220), (label, 1419, 372)), ledger)
    controls.click.assert_not_called()


@pytest.mark.parametrize("row", [("已领取.", 1419, 372), ("领取.", 1419, 544), ("一键领取", 1419, 372)])
def test_recheck_rejects_moved_or_replaced_dotted_button(ledger, controls, row):
    title = ("收集奖励", 545, 220)
    controls.observe.return_value = view(title, row)
    with pytest.raises(Intervention, match="已变化"):
        catalog._claim(view(title, ("领取.", 1419, 372)), ledger)
    controls.click.assert_not_called()


def test_recheck_rejects_dotted_button_outside_reward_list(ledger, controls):
    controls.observe.return_value = view(("领取.", 1419, 372))
    with pytest.raises(Intervention, match="已变化"):
        catalog._claim(view(("收集奖励", 545, 220), ("领取.", 1419, 372)), ledger)
    controls.click.assert_not_called()


def test_changed_punctuation_is_not_progress(ledger, controls):
    title = ("收集奖励", 545, 220)
    controls.observe.return_value = view(title, ("领取", 1419, 372))
    with pytest.raises(Intervention, match="未变化"):
        catalog._claim(view(title, ("领取.", 1419, 372)), ledger)
    controls.click.assert_called_once_with(1419, 372)


@pytest.mark.parametrize("other", [
    ("UID:987654321", 96, 1052), ("消耗星琼", 960, 487), ("是否放弃", 960, 515),
])
def test_new_prompt_during_button_recheck_is_never_accepted(ledger, controls, other):
    rows = (("收集奖励", 545, 220), ("一键领取", 1410, 888))
    controls.observe.return_value = view(*rows, other)
    with pytest.raises(Intervention):
        catalog._claim(view(*rows), ledger)
    controls.click.assert_not_called()
