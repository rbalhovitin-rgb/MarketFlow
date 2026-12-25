import pytest

from portfolio_backtest import PortfolioBacktest


def trade(symbol, entry, exit_, result):
    return {
        "symbol": symbol,
        "entry_time": entry,
        "exit_time": exit_,
        "return_percent": result,
    }


def test_one_profitable_trade_uses_only_ten_percent():
    engine = PortfolioBacktest(initial_balance=10000)
    report = engine.run([trade("BTCUSDT", 1, 2, 10)])

    assert report["trades"] == 1
    assert report["final_equity"] == pytest.approx(10100)
    assert report["total_return"] == pytest.approx(1)


def test_losing_trade_does_not_lose_entire_balance():
    engine = PortfolioBacktest(initial_balance=10000)
    report = engine.run([trade("BTCUSDT", 1, 2, -10)])

    assert report["final_equity"] == pytest.approx(9900)
    assert report["total_return"] == pytest.approx(-1)


def test_maximum_five_positions():
    engine = PortfolioBacktest(
        initial_balance=10000,
        position_size=0.10,
        max_open_positions=5,
    )

    trades = [
        trade(f"COIN{i}", 1, 10, 5)
        for i in range(7)
    ]

    report = engine.run(trades)

    assert report["trades"] == 5
    assert report["skipped_trades"] == 2


def test_new_position_can_open_after_previous_closes():
    engine = PortfolioBacktest(initial_balance=10000)

    trades = [
        trade("BTCUSDT", 1, 2, 5),
        trade("ETHUSDT", 2, 3, 5),
    ]

    report = engine.run(trades)

    assert report["trades"] == 2
    assert report["skipped_trades"] == 0


def test_compounding_uses_current_equity():
    engine = PortfolioBacktest(
        initial_balance=10000,
        position_size=0.10,
        max_open_positions=1,
    )

    trades = [
        trade("BTCUSDT", 1, 2, 10),
        trade("ETHUSDT", 3, 4, 10),
    ]

    report = engine.run(trades)

    assert report["final_equity"] == pytest.approx(10201)


def test_simultaneous_exits_are_processed_before_entries():
    engine = PortfolioBacktest(
        initial_balance=10000,
        position_size=0.10,
        max_open_positions=1,
    )

    trades = [
        trade("BTCUSDT", 1, 2, 0),
        trade("ETHUSDT", 2, 3, 0),
    ]

    report = engine.run(trades)

    assert report["trades"] == 2
    assert report["skipped_trades"] == 0


def test_drawdown_is_calculated_from_realized_equity():
    engine = PortfolioBacktest(initial_balance=10000)

    report = engine.run([
        trade("BTCUSDT", 1, 2, 10),
        trade("ETHUSDT", 3, 4, -10),
    ])

    assert report["max_drawdown"] > 0
    assert report["final_equity"] < 10100


def test_invalid_trade_time_is_rejected():
    engine = PortfolioBacktest()

    with pytest.raises(ValueError):
        engine.run([trade("BTCUSDT", 2, 2, 5)])


def test_missing_trade_field_is_rejected():
    engine = PortfolioBacktest()

    with pytest.raises(ValueError):
        engine.run([{"symbol": "BTCUSDT"}])


def test_portfolio_aggregates_trades_from_multiple_coins():
    from portfolio_backtest import run_portfolio_backtests

    results = [
        {
            "status": "OK",
            "symbol": "BTCUSDT",
            "portfolio_trades": {
                5: [trade("BTCUSDT", 1, 2, 10)]
            },
        },
        {
            "status": "OK",
            "symbol": "ETHUSDT",
            "portfolio_trades": {
                5: [trade("ETHUSDT", 3, 4, 10)]
            },
        },
    ]

    reports = run_portfolio_backtests(
        results,
        horizons=(5,),
        initial_balance=10000,
    )

    report = reports[5]
    assert report["successful_coins"] == 2
    assert report["source_trades"] == 2
    assert report["trades"] == 2
    assert report["final_equity"] == pytest.approx(10201)


def test_portfolio_ignores_failed_coins():
    from portfolio_backtest import run_portfolio_backtests

    results = [
        {
            "status": "OK",
            "symbol": "BTCUSDT",
            "portfolio_trades": {
                5: [trade("BTCUSDT", 1, 2, 5)]
            },
        },
        {
            "status": "ERROR",
            "symbol": "BADUSDT",
            "error": "test error",
        },
    ]

    report = run_portfolio_backtests(
        results,
        horizons=(5,),
        initial_balance=10000,
    )[5]

    assert report["successful_coins"] == 1
    assert report["failed_coins"] == 1
    assert report["trades"] == 1


def test_portfolio_horizons_are_calculated_separately():
    from portfolio_backtest import run_portfolio_backtests

    results = [{
        "status": "OK",
        "symbol": "BTCUSDT",
        "portfolio_trades": {
            5: [trade("BTCUSDT", 1, 2, 10)],
            10: [trade("BTCUSDT", 1, 2, -10)],
        },
    }]

    reports = run_portfolio_backtests(
        results,
        horizons=(5, 10),
        initial_balance=10000,
    )

    assert reports[5]["final_equity"] == pytest.approx(10100)
    assert reports[10]["final_equity"] == pytest.approx(9900)

def test_skipped_overlapping_trade_cannot_close_active_position():
    engine = PortfolioBacktest(
        initial_balance=10000,
        position_size=0.10,
        max_open_positions=5,
    )

    trades = [
        trade("BTCUSDT", 1, 10, 10),
        trade("BTCUSDT", 2, 3, -50),
    ]

    report = engine.run(trades)

    assert report["trades"] == 1
    assert report["final_equity"] == pytest.approx(10100)
    assert report["open_positions"] == 0


@pytest.mark.parametrize("value", [float("nan"), float("inf"), float("-inf")])
def test_invalid_initial_balance_is_rejected(value):
    with pytest.raises(ValueError):
        PortfolioBacktest(initial_balance=value)


@pytest.mark.parametrize("value", [float("nan"), float("inf"), float("-inf")])
def test_invalid_position_size_is_rejected(value):
    with pytest.raises(ValueError):
        PortfolioBacktest(position_size=value)


@pytest.mark.parametrize("value", [1.5, 0, -1, True])
def test_invalid_max_open_positions_is_rejected(value):
    with pytest.raises(ValueError):
        PortfolioBacktest(max_open_positions=value)


@pytest.mark.parametrize("field_value", [1.5, True])
def test_non_integer_trade_timestamp_is_rejected(field_value):
    engine = PortfolioBacktest()
    with pytest.raises(ValueError):
        engine.run([trade("BTCUSDT", field_value, 3, 5)])


@pytest.mark.parametrize("field_value", [float("nan"), float("inf"), float("-inf")])
def test_non_finite_trade_return_is_rejected(field_value):
    engine = PortfolioBacktest()
    with pytest.raises(ValueError):
        engine.run([trade("BTCUSDT", 1, 2, field_value)])


def test_empty_symbol_is_rejected():
    engine = PortfolioBacktest()
    with pytest.raises(ValueError):
        engine.run([trade("   ", 1, 2, 5)])


def test_unrealized_loss_is_included_in_max_drawdown():
    engine = PortfolioBacktest(initial_balance=10000)
    item = trade("BTCUSDT", 1, 4, 10)
    item["entry_price"] = 100
    item["mark_prices"] = [{"time": 2, "price": 90}]

    report = engine.run([item])

    assert report["max_drawdown"] == pytest.approx(1.0)
    assert report["final_equity"] == pytest.approx(10100)


def test_unrealized_recovery_updates_equity_without_changing_final_result():
    engine = PortfolioBacktest(initial_balance=10000)
    item = trade("BTCUSDT", 1, 5, 10)
    item["entry_price"] = 100
    item["mark_prices"] = [
        {"time": 2, "price": 90},
        {"time": 3, "price": 105},
    ]

    report = engine.run([item])

    assert report["max_drawdown"] == pytest.approx(1.0)
    assert report["final_equity"] == pytest.approx(10100)


def test_mark_at_exit_timestamp_is_applied_before_exit():
    engine = PortfolioBacktest(initial_balance=10000)
    item = trade("BTCUSDT", 1, 2, 10)
    item["entry_price"] = 100
    item["mark_prices"] = [{"time": 2, "price": 90}]

    report = engine.run([item])

    assert report["max_drawdown"] == pytest.approx(1.0)
    assert report["final_equity"] == pytest.approx(10100)
    assert report["open_positions"] == 0


def test_mark_events_from_skipped_overlapping_trade_are_ignored():
    engine = PortfolioBacktest(initial_balance=10000)
    active = trade("BTCUSDT", 1, 5, 10)
    active["entry_price"] = 100
    skipped = trade("BTCUSDT", 2, 3, -50)
    skipped["entry_price"] = 100
    skipped["mark_prices"] = [{"time": 3, "price": 1}]

    report = engine.run([active, skipped])

    assert report["trades"] == 1
    assert report["final_equity"] == pytest.approx(10100)
    assert report["max_drawdown"] == pytest.approx(0)


@pytest.mark.parametrize("bad_price", [0, -1, float("nan"), float("inf"), float("-inf")])
def test_invalid_mark_price_is_rejected(bad_price):
    engine = PortfolioBacktest()
    item = trade("BTCUSDT", 1, 4, 5)
    item["entry_price"] = 100
    item["mark_prices"] = [{"time": 2, "price": bad_price}]

    with pytest.raises(ValueError):
        engine.run([item])


def test_mark_timestamp_must_be_after_entry_and_no_later_than_exit():
    engine = PortfolioBacktest()
    item = trade("BTCUSDT", 1, 4, 5)
    item["entry_price"] = 100
    item["mark_prices"] = [{"time": 1, "price": 95}]

    with pytest.raises(ValueError):
        engine.run([item])
