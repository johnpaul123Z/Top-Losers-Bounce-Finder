from datetime import datetime, timezone
from types import SimpleNamespace

from options_bot.contracts import is_option_symbol, parse_occ
from options_bot.dashboard import options_realized_pnl, orders_after_reset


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


def test_pnl_reset_drops_earlier_fills():
    before = SimpleNamespace(filled_at=datetime(2026, 12, 16, 14, 0, tzinfo=timezone.utc))
    after = SimpleNamespace(filled_at=datetime(2026, 12, 16, 15, 30, tzinfo=timezone.utc))
    kept = orders_after_reset([before, after], "2026-12-16T15:02:48+00:00")
    assert kept == [after]


def test_daily_pnl_uses_the_chicago_sell_date():
    orders = [
        SimpleNamespace(
            symbol="QQQ261216C00636000",
            side="buy",
            filled_qty=1,
            filled_avg_price=2.30,
            filled_at=datetime(2026, 12, 16, 14, 31, tzinfo=timezone.utc),
        ),
        SimpleNamespace(
            symbol="QQQ261216C00636000",
            side="sell",
            filled_qty=1,
            filled_avg_price=2.01,
            filled_at=datetime(2026, 12, 16, 14, 38, tzinfo=timezone.utc),
        ),
        SimpleNamespace(
            symbol="QQQ261215P00631000",
            side="buy",
            filled_qty=1,
            filled_avg_price=3.96,
            filled_at=datetime(2026, 12, 15, 20, 11, tzinfo=timezone.utc),
        ),
        SimpleNamespace(
            symbol="QQQ261215P00631000",
            side="sell",
            filled_qty=1,
            filled_avg_price=4.23,
            filled_at=datetime(2026, 12, 15, 20, 21, tzinfo=timezone.utc),
        ),
    ]
    stats = options_realized_pnl(orders, multiplier=100)
    assert stats["realizedPnl"] == -2.0
    by_day = {row["date"]: row for row in stats["dailyPnl"]}
    assert by_day["2026-12-16"]["realizedPnl"] == -29.0
    assert by_day["2026-12-15"]["realizedPnl"] == 27.0
    assert stats["dailyPnl"][0]["date"] == "2026-12-16"
