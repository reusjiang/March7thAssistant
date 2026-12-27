"""螺丝咕姆商店的单次支付、预算和到账核实。"""
from unittest.mock import Mock, call

import pytest
from PIL import Image

from tasks.weekly.unknowable_ui import Frame, Label
from tools.expansion import shop


def test_shopping_only_enabled_for_high_difficulty_without_savings_goal():
    assert shop.enabled(4, "首通")
    assert shop.enabled(5, "行者之道·远行")
    assert not shop.enabled(3, "首通")
    assert not shop.enabled(5, "保留宇宙碎片到首领区域")
    assert not shop.enabled(4, "行者之道，已毁的信用点帝国，持有至少1000个宇宙碎片")


def store(*extra, balance=352, price=200, single=True):
    labels = (("寰宇蝗灾", 174, 41), ("祝福商店", 145, 90), ("商品列表", 182, 181),
              ("批量选择", 1350, 189), (str(balance), 1744, 65), ("购买", 1750, 981),
              ("星间构筑·亚共晶体", 1660, 148), ("星间构筑…", 170, 388),
              ("提供护盾时，获得额外护盾", 1654, 426), ("200", 170, 476),
              (str(price), 1540, 980), *extra)
    image = Image.new("RGB", (1920, 1080))
    image.paste("white", (1208, 182, 1224, 197) if single else (1244, 182, 1260, 197))
    return Frame(image, [Label(s, (x, y)) for s, x, y in labels])


@pytest.fixture
def inputs(monkeypatch):
    io = Mock()
    for name in ("click", "sleep", "observe", "key"):
        monkeypatch.setattr(shop, name, getattr(io, name))
    monkeypatch.setattr(shop, "SLOTS", (170,))
    return io


def test_shop_checks_price_and_receipt(inputs):
    base = store()
    receipt = store(("已售罄", 170, 470), balance=152)
    inputs.observe.side_effect = [base, base, base, base, receipt, receipt, Frame(base.image)]
    shop.buy(base, inputs.guard)
    assert inputs.click.call_args_list == [call(170, 318), call(170, 318), call(1750, 981)]
    inputs.key.assert_called_once_with("esc")


@pytest.mark.parametrize("receipt", [store(balance=152), store(("已售罄", 170, 475)),
                                     store(("已售罄", 386, 475), balance=152)])
def test_shop_never_repeats_uncertain_payment(inputs, receipt):
    base = store()
    inputs.observe.side_effect = [base] * 3 + [receipt] * 6
    with pytest.raises(shop.Intervention, match="重复支付"):
        shop.buy(base, inputs.guard)
    assert inputs.click.call_args_list.count(call(1750, 981)) == 1


@pytest.mark.parametrize("base", [store(balance=52), store(price=100), store(balance=150), store(single=False)])
def test_shop_skips_if_short_of_funds_or_price_mismatch_or_bulk(inputs, base):
    inputs.observe.return_value = base
    shop.buy(base, inputs.guard)
    assert call(1750, 981) not in inputs.click.call_args_list


def test_shop_blocks_unrelated_currency(inputs):
    with pytest.raises(shop.Intervention):
        shop.buy(store(("消耗星琼", 960, 520)), inputs.guard)
    inputs.click.assert_not_called()


def test_wait_for_shop_controls_without_toggling_bulk(inputs):
    ready = store()
    inputs.observe.side_effect = [ready] * 4 + [store(("已售罄", 170, 470), balance=152), ready, ready]
    shop.buy(store(single=False), inputs.guard)
    assert inputs.click.call_args_list == [call(170, 318), call(170, 318), call(1750, 981)]


def rest(*extra, budget=262):
    labels = (("寰宇蝗灾", 144, 52), ("事件", 128, 80), ("休息区", 240, 925),
              ("查看已有祝福", 1579, 66), (str(budget), 1784, 66),
              ("米购买1个1星祝福。", 1475, 226), ("消耗80宇宙碎片。", 1454, 269),
              ("米购买1个奇物。", 1456, 404), ("消耗120宇宙碎片。", 1460, 447),
              ("米离开。", 1410, 762), ("离开这里。", 1412, 804), *extra)
    return Frame(Image.new("RGB", (1920, 1080)), [Label(s, (x, y)) for s, x, y in labels])


def test_rest_curio_confirmed_once(inputs):
    goal = {}
    assert shop.rest_step(rest(), goal)
    confirm = rest(("确认", 1704, 498))
    assert not shop.rest_step(confirm, {})
    assert not shop.rest_step(rest(("确认", 1704, 310)), goal)
    assert not shop.rest_step(rest(("确认", 1704, 498), budget=152), goal)
    assert shop.rest_step(confirm, goal)
    assert goal["rest_expected"] == 142
    assert not shop.rest_step(confirm, goal)
    assert not shop.rest_step(rest(), goal)
    assert inputs.click.call_args_list == [call(1456, 404), call(1704, 498)]


def test_rest_blessing_or_exit_if_short_of_fragments(inputs):
    assert shop.rest_step(rest(budget=80), {})
    assert shop.rest_step(rest(budget=79), {})
    assert not shop.rest_step(rest(("星琼", 1500, 222)), {})
    assert inputs.click.call_args_list == [call(1475, 226), call(1412, 804)]


def upgrade(*, balance=540, charged=160, done=False):
    labels = (("寰宇蝗灾", 143, 52), ("祝福强化", 152, 80), ("··所有祝福", 114, 190),
              (str(balance), 1740, 66), ("湮灭回归不等式", 1531, 146),
              ("灭回归不等式", 1034, 399), ("已强化" if done else "160", 1037, 472),
              ("强化后效果", 1508, 509), (f"×{charged}", 1520, 984), ("强化", 1716, 984))
    return Frame(Image.new("RGB", (1920, 1080)), [Label(s, (x, y)) for s, x, y in labels])


def test_upgrade_requires_full_title_price_and_receipt(inputs, monkeypatch):
    monkeypatch.setattr(shop, "SLOTS", (1034,))
    initial = upgrade()
    receipt = upgrade(balance=380, done=True)
    inputs.observe.side_effect = [initial, receipt, receipt]
    shop.enhance(initial, inputs.guard)
    assert inputs.click.call_args_list == [call(1034, 398), call(1716, 984)]
    inputs.key.assert_called_once_with("esc")


def test_upgrade_skips_changed_price_or_unverified_receipt(inputs, monkeypatch):
    monkeypatch.setattr(shop, "SLOTS", (1034,))
    inputs.observe.return_value = upgrade(charged=130)
    shop.enhance(upgrade(), inputs.guard)
    assert call(1716, 984) not in inputs.click.call_args_list
    inputs.observe.return_value = upgrade()
    with pytest.raises(shop.Intervention, match="强化结果"):
        shop.enhance(upgrade(), inputs.guard)
    assert inputs.click.call_args_list.count(call(1716, 984)) == 1
