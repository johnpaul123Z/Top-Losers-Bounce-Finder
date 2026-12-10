from types import SimpleNamespace

from options_bot.contracts import is_option_symbol, parse_occ
from options_bot.dashboard import options_realized_pnl


def test_parse_qqq_occ_call():
    parsed = parse_occ("QQQ261211C00633000")
    assert parsed["underlying"] == "QQQ"
    assert parsed["option_type"] == "call"
    assert parsed["strike"] == 633.0
    assert parsed["expiration"] == "2026-12-11"
    assert is_option_symbol("QQQ261211C00633000")
    assert not is_option_symbol("QQQ")


def test_options_fifo_includes_100_multiplier():
    orders = [
        SimpleNamespace(symbol="QQQ261211C00633000", side="buy", filled_qty=1, filled_avg_price=2.00),
        SimpleNamespace(symbol="QQQ261211C00633000", side="sell", filled_qty=1, filled_avg_price=3.00),
    ]
    stats = options_realized_pnl(orders, multiplier=100)
    assert stats["realizedPnl"] == 100.0
    assert stats["closedTrades"] == 1
    assert stats["wins"] == 1
