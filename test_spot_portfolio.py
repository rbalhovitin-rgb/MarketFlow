
import os
import tempfile
import sqlite3

import pytest

from spot_portfolio import (
    init_portfolio,
    get_wallet,
    buy_spot,
    sell_open_position,
    get_trade_history,
    check_position_exit,
    check_position_exit_price,
)


def create_test_db(folder):
    db_path = os.path.join(folder, "test_spot.db")
    init_portfolio(1000, db_path=db_path)
    return db_path


def test_initial_wallet():
    with tempfile.TemporaryDirectory() as folder:
        db_path = create_test_db(folder)

        wallet = get_wallet(db_path=db_path)

        assert wallet["initial_balance"] == 1000
        assert wallet["usdt_balance"] == 1000
        assert wallet["open_positions"] == 0


def test_buy_spot():
    with tempfile.TemporaryDirectory() as folder:
        db_path = create_test_db(folder)

        result = buy_spot(
            "BTCUSDT",
            price=50000,
            budget=100,
            fee_rate=0.001,
            db_path=db_path,
        )

        assert result["status"] == "BOUGHT"
        assert result["symbol"] == "BTCUSDT"
        assert result["btc_quantity"] > 0
        assert result["spent_usdt"] == pytest.approx(100)
        assert result["buy_fee"] == pytest.approx(0.1)
        assert result["btc_quantity"] == pytest.approx(0.001998)

        wallet = get_wallet(db_path=db_path)
        assert wallet["open_positions"] == 1
        assert wallet["usdt_balance"] == pytest.approx(900)
        assert wallet["btc_quantity"] == pytest.approx(0.001998)


def test_duplicate_buy_is_rejected():
    with tempfile.TemporaryDirectory() as folder:
        db_path = create_test_db(folder)

        first = buy_spot(
            "BTCUSDT", 50000, budget=100, db_path=db_path
        )
        second = buy_spot(
            "BTCUSDT", 50000, budget=100, db_path=db_path
        )

        assert first["status"] == "BOUGHT"
        assert second["status"] == "SKIPPED"
        assert second["trade_id"] == first["trade_id"]

        assert get_wallet(db_path=db_path)["open_positions"] == 1


def test_sell_open_position():
    with tempfile.TemporaryDirectory() as folder:
        db_path = create_test_db(folder)

        buy_spot(
            "BTCUSDT", 50000, budget=100,
            fee_rate=0.001, db_path=db_path
        )

        result = sell_open_position(
            price=51000,
            reason="TEST_TP",
            fee_rate=0.001,
            db_path=db_path,
        )

        assert result["status"] == "SOLD"
        assert result["pnl"] == pytest.approx(1.796102)

        wallet = get_wallet(db_path=db_path)
        assert wallet["open_positions"] == 0
        assert wallet["usdt_balance"] > 1000

        history = get_trade_history(db_path=db_path)
        assert len(history) == 1
        assert history[0]["status"] == "CLOSED"


def test_sell_without_open_position():
    with tempfile.TemporaryDirectory() as folder:
        db_path = create_test_db(folder)

        result = sell_open_position(
            price=50000,
            db_path=db_path,
        )

        assert result["status"] == "NO_POSITION"
        assert get_wallet(db_path=db_path)["usdt_balance"] == 1000


@pytest.mark.parametrize("price", [0, -1])
def test_buy_rejects_invalid_price(price):
    with tempfile.TemporaryDirectory() as folder:
        db_path = create_test_db(folder)

        with pytest.raises(ValueError):
            buy_spot("BTCUSDT", price, budget=100, db_path=db_path)


@pytest.mark.parametrize("budget", [0, -100])
def test_buy_rejects_invalid_budget(budget):
    with tempfile.TemporaryDirectory() as folder:
        db_path = create_test_db(folder)

        with pytest.raises(ValueError):
            buy_spot("BTCUSDT", 50000, budget=budget, db_path=db_path)


@pytest.mark.parametrize("fee_rate", [-0.1, 1, 1.5])
def test_buy_rejects_invalid_fee(fee_rate):
    with tempfile.TemporaryDirectory() as folder:
        db_path = create_test_db(folder)

        with pytest.raises(ValueError):
            buy_spot(
                "BTCUSDT", 50000, budget=100,
                fee_rate=fee_rate, db_path=db_path
            )


@pytest.mark.parametrize("stop_loss", [0, -100, 50000, 51000])
def test_buy_rejects_invalid_stop_loss(stop_loss):
    with tempfile.TemporaryDirectory() as folder:
        db_path = create_test_db(folder)

        with pytest.raises(ValueError):
            buy_spot(
                "BTCUSDT", 50000, budget=100,
                stop_loss=stop_loss,
                take_profit=52000,
                db_path=db_path,
            )


@pytest.mark.parametrize("take_profit", [0, -100, 50000, 49000])
def test_buy_rejects_invalid_take_profit(take_profit):
    with tempfile.TemporaryDirectory() as folder:
        db_path = create_test_db(folder)

        with pytest.raises(ValueError):
            buy_spot(
                "BTCUSDT", 50000, budget=100,
                stop_loss=49000,
                take_profit=take_profit,
                db_path=db_path,
            )


@pytest.mark.parametrize(
    "stop_loss, take_profit",
    [
        (49000, None),
        (None, 52000),
    ],
)
def test_buy_requires_both_exit_levels(stop_loss, take_profit):
    with tempfile.TemporaryDirectory() as folder:
        db_path = create_test_db(folder)

        with pytest.raises(ValueError):
            buy_spot(
                "BTCUSDT", 50000, budget=100,
                stop_loss=stop_loss,
                take_profit=take_profit,
                db_path=db_path,
            )


@pytest.mark.parametrize("symbol", ["", " ", None])
def test_buy_rejects_invalid_symbol(symbol):
    with tempfile.TemporaryDirectory() as folder:
        db_path = create_test_db(folder)

        with pytest.raises((ValueError, TypeError)):
            buy_spot(
                symbol,
                price=50000,
                budget=100,
                db_path=db_path,
            )


@pytest.mark.parametrize("price", [float("nan"), float("inf"), float("-inf")])
def test_buy_rejects_non_finite_price(price):
    with tempfile.TemporaryDirectory() as folder:
        db_path = create_test_db(folder)

        with pytest.raises(ValueError):
            buy_spot("BTCUSDT", price, budget=100, db_path=db_path)


@pytest.mark.parametrize("budget", [float("nan"), float("inf"), float("-inf")])
def test_buy_rejects_non_finite_budget(budget):
    with tempfile.TemporaryDirectory() as folder:
        db_path = create_test_db(folder)

        with pytest.raises(ValueError):
            buy_spot("BTCUSDT", 50000, budget=budget, db_path=db_path)


@pytest.mark.parametrize("fee_rate", [float("nan"), float("inf"), float("-inf")])
def test_buy_rejects_non_finite_fee(fee_rate):
    with tempfile.TemporaryDirectory() as folder:
        db_path = create_test_db(folder)

        with pytest.raises(ValueError):
            buy_spot(
                "BTCUSDT",
                50000,
                budget=100,
                fee_rate=fee_rate,
                db_path=db_path,
            )


@pytest.mark.parametrize("fee_rate", [-0.1, 1, 1.5, float("nan"), float("inf")])
def test_sell_rejects_invalid_fee(fee_rate):
    with tempfile.TemporaryDirectory() as folder:
        db_path = create_test_db(folder)

        buy_spot(
            "BTCUSDT",
            50000,
            budget=100,
            db_path=db_path,
        )

        with pytest.raises(ValueError):
            sell_open_position(
                price=51000,
                fee_rate=fee_rate,
                db_path=db_path,
            )


@pytest.mark.parametrize("price", [float("nan"), float("inf"), float("-inf")])
def test_sell_rejects_non_finite_price(price):
    with tempfile.TemporaryDirectory() as folder:
        db_path = create_test_db(folder)

        buy_spot(
            "BTCUSDT",
            50000,
            budget=100,
            db_path=db_path,
        )

        with pytest.raises(ValueError):
            sell_open_position(price=price, db_path=db_path)
def test_failed_buy_does_not_change_portfolio():
    with tempfile.TemporaryDirectory() as folder:
        db_path = create_test_db(folder)

        wallet_before = get_wallet(db_path=db_path)
        history_before = get_trade_history(db_path=db_path)

        with pytest.raises(ValueError):
            buy_spot(
                "BTCUSDT",
                price=50000,
                budget=100,
                stop_loss=51000,
                take_profit=52000,
                db_path=db_path,
            )

        wallet_after = get_wallet(db_path=db_path)
        history_after = get_trade_history(db_path=db_path)

        assert wallet_after == wallet_before
        assert history_after == history_before


def test_failed_sell_does_not_change_portfolio():
    with tempfile.TemporaryDirectory() as folder:
        db_path = create_test_db(folder)

        buy_spot(
            "BTCUSDT",
            price=50000,
            budget=100,
            db_path=db_path,
        )

        wallet_before = get_wallet(db_path=db_path)
        history_before = get_trade_history(db_path=db_path)

        with pytest.raises(ValueError):
            sell_open_position(
                price=float("nan"),
                db_path=db_path,
            )

        wallet_after = get_wallet(db_path=db_path)
        history_after = get_trade_history(db_path=db_path)

        assert wallet_after == wallet_before
        assert history_after == history_before

@pytest.mark.parametrize(
    "high, low",
    [
        (float("nan"), 100),
        (float("inf"), 100),
        (float("-inf"), 100),
        (100, float("nan")),
        (100, float("inf")),
        (100, float("-inf")),
        (0, 0),
        (-1, -2),
        (90, 100),
    ],
)
def test_check_position_exit_rejects_invalid_candle_values(high, low):
    with tempfile.TemporaryDirectory() as folder:
        db_path = create_test_db(folder)

        with pytest.raises(ValueError):
            check_position_exit(high, low, db_path=db_path)

def test_round_trip_at_same_price_loses_only_fees():
    with tempfile.TemporaryDirectory() as folder:
        db_path = create_test_db(folder)

        buy_result = buy_spot(
            "BTCUSDT",
            price=50000,
            budget=100,
            fee_rate=0.001,
            db_path=db_path,
        )

        assert buy_result["status"] == "BOUGHT"

        sell_result = sell_open_position(
            price=50000,
            fee_rate=0.001,
            db_path=db_path,
        )

        assert sell_result["status"] == "SOLD"
        assert sell_result["pnl"] == pytest.approx(-0.1999)

        wallet = get_wallet(db_path=db_path)

        assert wallet["open_positions"] == 0
        assert wallet["usdt_balance"] == pytest.approx(999.8001)

@pytest.mark.parametrize(
    "limit",
    [True, False, 0, -1, 10.5, "10", None],
)
def test_get_trade_history_rejects_invalid_limit(limit):
    with pytest.raises(ValueError):
        get_trade_history(limit=limit)


@pytest.mark.parametrize(
    "price,budget,fee_rate",
    [
        (None, 100, 0.001),
        ("abc", 100, 0.001),
        (True, 100, 0.001),
        (50000, None, 0.001),
        (50000, True, 0.001),
        (50000, 100, None),
        (50000, 100, True),
    ],
)
def test_buy_spot_rejects_invalid_numeric_values(
    price, budget, fee_rate
):
    with pytest.raises(ValueError):
        buy_spot(
            symbol="BTCUSDT",
            price=price,
            budget=budget,
            stop_loss=49000,
            take_profit=52000,
            fee_rate=fee_rate,
        )


@pytest.mark.parametrize(
    "price,fee_rate",
    [
        (None, 0.001),
        ("abc", 0.001),
        (True, 0.001),
        (50000, None),
        (50000, True),
        (50000, float("nan")),
        (50000, float("inf")),
    ],
)
def test_sell_open_position_rejects_invalid_numeric_values(
    price, fee_rate
):
    with pytest.raises(ValueError):
        sell_open_position(
            price=price,
            fee_rate=fee_rate,
        )


@pytest.mark.parametrize(
    "high,low,fee_rate",
    [
        (None, 49000, 0.001),
        (52000, None, 0.001),
        ("abc", 49000, 0.001),
        (True, 49000, 0.001),
        (52000, 49000, None),
        (52000, 49000, True),
        (52000, 49000, float("nan")),
        (52000, 49000, float("inf")),
    ],
)
def test_check_position_exit_rejects_invalid_values(
    high, low, fee_rate
):
    with pytest.raises(ValueError):
        check_position_exit(
            high=high,
            low=low,
            fee_rate=fee_rate,
        )

@pytest.mark.parametrize(
    "initial_balance",
    [
        None,
        "abc",
        True,
        False,
        0,
        -100,
        float("nan"),
        float("inf"),
        float("-inf"),
    ],
)
def test_init_portfolio_rejects_invalid_initial_balance(
    initial_balance, tmp_path
):
    db_path = tmp_path / "invalid_balance.db"

    with pytest.raises(ValueError):
        init_portfolio(
            initial_balance=initial_balance,
            db_path=db_path,
        )

def test_init_portfolio_does_not_reset_existing_balance(tmp_path):
    db_path = tmp_path / "persistent_wallet.db"

    init_portfolio(initial_balance=1000, db_path=db_path)

    buy_spot(
        symbol="BTCUSDT",
        price=50000,
        budget=100,
        stop_loss=49000,
        take_profit=52000,
        db_path=db_path,
    )

    wallet_before = get_wallet(db_path=db_path)

    init_portfolio(initial_balance=5000, db_path=db_path)

    wallet_after = get_wallet(db_path=db_path)

    assert wallet_after["usdt_balance"] == pytest.approx(
        wallet_before["usdt_balance"]
    )
    assert wallet_after["btc_quantity"] == pytest.approx(
        wallet_before["btc_quantity"]
    )

def test_sell_open_position_rolls_back_if_trade_closing_fails(tmp_path):
    db_path = tmp_path / "test_portfolio.db"

    init_portfolio(initial_balance=1000, db_path=db_path)

    buy_result = buy_spot(
        symbol="BTCUSDT",
        price=50000,
        budget=100,
        db_path=db_path,
    )

    assert buy_result["status"] == "BOUGHT"

    balance_before = get_wallet(db_path=db_path)["usdt_balance"]

    # Создаём искусственную ошибку при закрытии сделки.
    with sqlite3.connect(db_path) as conn:
        conn.execute("""
            CREATE TRIGGER reject_trade_closing
            BEFORE UPDATE OF status ON spot_trades
            WHEN NEW.status = 'CLOSED'
            BEGIN
                SELECT RAISE(ABORT, 'Test closing error');
            END;
        """)

    # Продажа должна завершиться ошибкой.
    with pytest.raises(sqlite3.IntegrityError):
        sell_open_position(
            price=55000,
            db_path=db_path,
        )

    # Баланс должен остаться прежним.
    balance_after = get_wallet(db_path=db_path)["usdt_balance"]
    assert balance_after == balance_before

    # Позиция должна остаться открытой.
    with sqlite3.connect(db_path) as conn:
        status = conn.execute(
            "SELECT status FROM spot_trades WHERE id = ?",
            (buy_result["trade_id"],),
        ).fetchone()[0]

    assert status == "OPEN"

def test_buy_spot_rolls_back_if_trade_insert_fails(tmp_path):
    db_path = tmp_path / "test_portfolio.db"

    init_portfolio(initial_balance=1000, db_path=db_path)

    balance_before = get_wallet(db_path=db_path)["usdt_balance"]

    # Искусственно запрещаем добавление сделки.
    with sqlite3.connect(db_path) as conn:
        conn.execute("""
            CREATE TRIGGER reject_trade_insert
            BEFORE INSERT ON spot_trades
            BEGIN
                SELECT RAISE(ABORT, 'Test insert error');
            END;
        """)

    # Покупка должна завершиться ошибкой.
    with pytest.raises(sqlite3.IntegrityError):
        buy_spot(
            symbol="BTCUSDT",
            price=50000,
            budget=100,
            db_path=db_path,
        )

    # Деньги не должны списаться.
    balance_after = get_wallet(db_path=db_path)["usdt_balance"]
    assert balance_after == balance_before

    # Сделка не должна появиться.
    with sqlite3.connect(db_path) as conn:
        count = conn.execute(
            "SELECT COUNT(*) FROM spot_trades"
        ).fetchone()[0]

    assert count == 0

@pytest.mark.parametrize(
    "stop_loss, take_profit",
    [
        (0, 55000),
        (-100, 55000),
        (56000, 55000),
        (50000, 50000),
        ("invalid", 55000),
        (49000, "invalid"),
    ],
)
def test_check_position_exit_rejects_invalid_sl_tp(
    tmp_path,
    stop_loss,
    take_profit,
):
    db_path = tmp_path / "test_portfolio.db"

    init_portfolio(initial_balance=1000, db_path=db_path)

    buy_result = buy_spot(
        symbol="BTCUSDT",
        price=50000,
        budget=100,
        stop_loss=49000,
        take_profit=55000,
        db_path=db_path,
    )

    assert buy_result["status"] == "BOUGHT"

    # Намеренно повреждаем уровни в тестовой базе.
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            """
            UPDATE spot_trades
            SET stop_loss = ?, take_profit = ?
            WHERE id = ?
            """,
            (stop_loss, take_profit, buy_result["trade_id"]),
        )

    with pytest.raises(ValueError):
        check_position_exit(
            high=52000,
            low=48000,
            db_path=db_path,
        )

    # Проверяем, что позиция не была закрыта.
    with sqlite3.connect(db_path) as conn:
        status = conn.execute(
            "SELECT status FROM spot_trades WHERE id = ?",
            (buy_result["trade_id"],),
        ).fetchone()[0]

    assert status == "OPEN"

def test_check_position_exit_price_without_position():
    with tempfile.TemporaryDirectory() as folder:
        db_path = create_test_db(folder)

        result = check_position_exit_price(
            price=50000,
            db_path=db_path,
        )

        assert result is None
        assert get_wallet(db_path=db_path)["usdt_balance"] == 1000


def test_check_position_exit_price_triggers_stop_loss():
    with tempfile.TemporaryDirectory() as folder:
        db_path = create_test_db(folder)

        buy_spot(
            "BTCUSDT",
            50000,
            budget=100,
            fee_rate=0.001,
            stop_loss=49000,
            take_profit=52000,
            db_path=db_path,
        )

        result = check_position_exit_price(
            price=48900,
            db_path=db_path,
        )

        assert result["status"] == "SOLD"
        assert result["reason"] == "STOP_LOSS"
        assert get_wallet(db_path=db_path)["open_positions"] == 0


def test_check_position_exit_price_triggers_take_profit():
    with tempfile.TemporaryDirectory() as folder:
        db_path = create_test_db(folder)

        buy_spot(
            "BTCUSDT",
            50000,
            budget=100,
            fee_rate=0.001,
            stop_loss=49000,
            take_profit=52000,
            db_path=db_path,
        )

        result = check_position_exit_price(
            price=53000,
            db_path=db_path,
        )

        assert result["status"] == "SOLD"
        assert result["reason"] == "TAKE_PROFIT"
        assert result["exit_price"] == pytest.approx(52000)
        assert get_wallet(db_path=db_path)["open_positions"] == 0


def test_check_position_exit_price_keeps_position_open():
    with tempfile.TemporaryDirectory() as folder:
        db_path = create_test_db(folder)

        buy_spot(
            "BTCUSDT",
            50000,
            budget=100,
            fee_rate=0.001,
            stop_loss=49000,
            take_profit=52000,
            db_path=db_path,
        )

        result = check_position_exit_price(
            price=51000,
            db_path=db_path,
        )

        assert result is None
        assert get_wallet(db_path=db_path)["open_positions"] == 1


def test_check_position_exit_price_rejects_invalid_price():
    with tempfile.TemporaryDirectory() as folder:
        db_path = create_test_db(folder)

        with pytest.raises(ValueError):
            check_position_exit_price(
                price=float("nan"),
                db_path=db_path,
            )