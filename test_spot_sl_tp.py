
import os
import tempfile

import pytest

from spot_portfolio import (
    init_portfolio,
    buy_spot,
    check_position_exit,
    get_wallet,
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
