import os
import tempfile

import pytest

from spot_portfolio import (
    init_portfolio,
    buy_spot,
    check_position_exit,
    get_wallet,
    get_trade_history,
)


@pytest.mark.parametrize(
    "high, low, expected",
    [
        (51000, 49500, None),
        (52500, 50000, "TAKE_PROFIT"),
        (50500, 48500, "STOP_LOSS"),
        (52500, 48500, "STOP_LOSS"),
    ],
)
def test_position_exit(high, low, expected):
    with tempfile.TemporaryDirectory() as folder:
        db_path = os.path.join(folder, "test.db")

        init_portfolio(1000, db_path=db_path)

        result = buy_spot(
            "BTCUSDT",
            price=50000,
            budget=100,
            stop_loss=49000,
            take_profit=52000,
            db_path=db_path,
        )

        assert result["status"] == "BOUGHT"

        exit_result = check_position_exit(
            high,
            low,
            db_path=db_path,
        )

        wallet = get_wallet(db_path=db_path)

        if expected is None:
            assert exit_result is None
            assert wallet["open_positions"] == 1
        else:
            assert exit_result["reason"] == expected
            assert wallet["open_positions"] == 0


def test_check_position_exit_uses_provided_fee_rate(tmp_path):
    db_path = tmp_path / "fee_test.db"

    init_portfolio(db_path=db_path)

    buy_spot(
        "BTCUSDT",
        price=50000,
        budget=100,
        stop_loss=49000,
        take_profit=52000,
        db_path=db_path,
    )

    result = check_position_exit(
        high=52500,
        low=51000,
        fee_rate=0.01,
        db_path=db_path,
    )

    assert result["status"] == "SOLD"
    assert result["reason"] == "TAKE_PROFIT"

    history = get_trade_history(db_path=db_path)
    trade = history[0]

    expected_sell_fee = (
        trade["base_quantity"] * 52000 * 0.01
    )

    assert trade["sell_fee"] == pytest.approx(expected_sell_fee)
