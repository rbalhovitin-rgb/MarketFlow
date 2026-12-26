
import pytest

import pandas as pd

import trade_history


@pytest.fixture(autouse=True)
def test_db(tmp_path, monkeypatch):
    """Создаёт отдельную временную базу для тестов."""

    db_folder = tmp_path / "data"
    db_folder.mkdir()

    db_path = db_folder / "test_trade_history.db"

    monkeypatch.setattr(
        trade_history,
        "DB_FOLDER",
        str(db_folder)
    )

    monkeypatch.setattr(
        trade_history,
        "DB_NAME",
        str(db_path)
    )

    trade_history.init_db()

    return db_path


def test_database_created(test_db):
    assert test_db.exists()


def test_signals_table_created(test_db):
    with trade_history.get_connection() as conn:
        result = conn.execute("""
            SELECT name
            FROM sqlite_master
            WHERE type = 'table'
              AND name = 'signals'
        """).fetchone()

    assert result is not None


def test_record_buy_signal(test_db):
    signal_id = trade_history.record_signal(
        "BTCUSDT", "BUY", 100, 98, 104, 2
    )

    assert signal_id is not None

    with trade_history.get_connection() as conn:
        row = conn.execute(
            "SELECT symbol, signal, entry, sl, tp, rr, status "
            "FROM signals WHERE id = ?",
            (signal_id,)
        ).fetchone()

    assert row == ("BTCUSDT", "BUY", 100, 98, 104, 2, "OPEN")


def test_record_sell_signal(test_db):
    signal_id = trade_history.record_signal(
        "ETHUSDT", "SELL", 100, 102, 96, 2
    )

    assert signal_id is not None


def test_duplicate_open_signal_not_created(test_db):
    first_id = trade_history.record_signal(
        "BTCUSDT", "BUY", 100, 98, 104, 2
    )

    second_id = trade_history.record_signal(
        "BTCUSDT", "BUY", 105, 102, 110, 2
    )

    assert first_id == second_id

    with trade_history.get_connection() as conn:
        count = conn.execute(
            "SELECT COUNT(*) FROM signals"
        ).fetchone()[0]

    assert count == 1


def test_different_signals_can_be_recorded(test_db):
    buy_id = trade_history.record_signal(
        "BTCUSDT", "BUY", 100, 98, 104, 2
    )

    sell_id = trade_history.record_signal(
        "BTCUSDT", "SELL", 100, 102, 96, 2
    )

    assert buy_id != sell_id


def test_wait_signal_not_recorded(test_db):
    result = trade_history.record_signal(
        "BTCUSDT", "WAIT", 100, 98, 104, 2
    )

    assert result is None

    with trade_history.get_connection() as conn:
        count = conn.execute(
            "SELECT COUNT(*) FROM signals"
        ).fetchone()[0]

    assert count == 0


@pytest.mark.parametrize(
    "price_data",
    [
        (0, 98, 104, 2),
        (-100, 98, 104, 2),
        (100, 0, 104, 2),
        (100, 98, 0, 2),
        (100, 98, 104, 0),
        (float("nan"), 98, 104, 2),
        (float("inf"), 98, 104, 2),
        (100, float("nan"), 104, 2),
        (100, 98, float("inf"), 2),
        (100, 98, 104, float("nan")),
        ("invalid", 98, 104, 2),
        (None, 98, 104, 2),
    ],
)
def test_invalid_buy_parameters_not_recorded(test_db, price_data):
    result = trade_history.record_signal(
        "BTCUSDT", "BUY", *price_data
    )

    assert result is None

    with trade_history.get_connection() as conn:
        count = conn.execute(
            "SELECT COUNT(*) FROM signals"
        ).fetchone()[0]

    assert count == 0


@pytest.mark.parametrize(
    "symbol",
    ["", " ", None],
)
def test_invalid_symbol_not_recorded(test_db, symbol):
    result = trade_history.record_signal(
        symbol, "BUY", 100, 98, 104, 2
    )

    assert result is None


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (
            1700000000000,
            "2023-11-14T22:13:20+00:00"
        ),
        (
            "2023-11-14T22:13:20+00:00",
            "2023-11-14T22:13:20+00:00"
        ),
        (
            "2023-11-14 22:13:20",
            "2023-11-14T22:13:20+00:00"
        ),
    ],
)
def test_to_utc_datetime_valid_values(value, expected):
    result = trade_history._to_utc_datetime(value)

    assert result.isoformat() == expected


@pytest.mark.parametrize(
    "value",
    [
        float("nan"),
        float("inf"),
        float("-inf"),
        "invalid-date",
    ],
)
def test_to_utc_datetime_invalid_values(value):
    with pytest.raises(ValueError):
        trade_history._to_utc_datetime(value)



def prepare_open_signal(signal):
    if signal == "BUY":
        trade_id = trade_history.record_signal(
            "BTCUSDT", "BUY", 100, 98, 104, 2
        )
    else:
        trade_id = trade_history.record_signal(
            "BTCUSDT", "SELL", 100, 102, 96, 2
        )

    with trade_history.get_connection() as conn:
        conn.execute(
            """
            UPDATE signals
            SET created_at = ?
            WHERE id = ?
            """,
            ("2024-01-01T00:00:00+00:00", trade_id)
        )

    return trade_id



def test_buy_signal_closes_by_stop_loss(tmp_path, monkeypatch):
    trade_id = prepare_open_signal("BUY")

    candles = pd.DataFrame([
        {
            "time": 1704067200000,
            "high": 101,
            "low": 97,
        }
    ])

    trade_history.update_open_signals("BTCUSDT", candles)

    with trade_history.get_connection() as conn:
        row = conn.execute(
            "SELECT status, result FROM signals WHERE id = ?",
            (trade_id,)
        ).fetchone()

    assert row == ("CLOSED", "SL")


def test_buy_signal_closes_by_take_profit(tmp_path, monkeypatch):
    trade_id = prepare_open_signal("BUY")

    candles = pd.DataFrame([
        {
            "time": 1704067200000,
            "high": 105,
            "low": 99,
        }
    ])

    trade_history.update_open_signals("BTCUSDT", candles)

    with trade_history.get_connection() as conn:
        row = conn.execute(
            "SELECT status, result FROM signals WHERE id = ?",
            (trade_id,)
        ).fetchone()

    assert row == ("CLOSED", "TP")


def test_buy_signal_stop_loss_has_priority(tmp_path, monkeypatch):
    trade_id = prepare_open_signal("BUY")

    candles = pd.DataFrame([
        {
            "time": 1704067200000,
            "high": 105,
            "low": 97,
        }
    ])

    trade_history.update_open_signals("BTCUSDT", candles)

    with trade_history.get_connection() as conn:
        row = conn.execute(
            "SELECT status, result FROM signals WHERE id = ?",
            (trade_id,)
        ).fetchone()

    assert row == ("CLOSED", "SL")


def test_sell_signal_closes_by_stop_loss(tmp_path, monkeypatch):
    trade_id = prepare_open_signal("SELL")

    candles = pd.DataFrame([
        {
            "time": 1704067200000,
            "high": 103,
            "low": 99,
        }
    ])

    trade_history.update_open_signals("BTCUSDT", candles)

    with trade_history.get_connection() as conn:
        row = conn.execute(
            "SELECT status, result FROM signals WHERE id = ?",
            (trade_id,)
        ).fetchone()

    assert row == ("CLOSED", "SL")


def test_sell_signal_closes_by_take_profit(tmp_path, monkeypatch):
    trade_id = prepare_open_signal("SELL")

    candles = pd.DataFrame([
        {
            "time": 1704067200000,
            "high": 101,
            "low": 95,
        }
    ])

    trade_history.update_open_signals("BTCUSDT", candles)

    with trade_history.get_connection() as conn:
        row = conn.execute(
            "SELECT status, result FROM signals WHERE id = ?",
            (trade_id,)
        ).fetchone()

    assert row == ("CLOSED", "TP")


def test_signal_stays_open_when_no_level_is_hit(tmp_path, monkeypatch):
    trade_id = prepare_open_signal("BUY")

    candles = pd.DataFrame([
        {
            "time": 1704067200000,
            "high": 103,
            "low": 99,
        }
    ])

    trade_history.update_open_signals("BTCUSDT", candles)

    with trade_history.get_connection() as conn:
        row = conn.execute(
            "SELECT status, result FROM signals WHERE id = ?",
            (trade_id,)
        ).fetchone()

    assert row == ("OPEN", None)


def test_signal_ignores_candles_before_entry(tmp_path, monkeypatch):
    trade_id = prepare_open_signal("BUY")

    candles = pd.DataFrame([
        {
            "time": 1704067140000,
            "high": 105,
            "low": 97,
        }
    ])

    trade_history.update_open_signals("BTCUSDT", candles)

    with trade_history.get_connection() as conn:
        row = conn.execute(
            "SELECT status, result FROM signals WHERE id = ?",
            (trade_id,)
        ).fetchone()

    assert row == ("OPEN", None)


def test_update_signals_rejects_missing_columns(tmp_path, monkeypatch):
    prepare_open_signal("BUY")

    candles = pd.DataFrame([
        {
            "time": 1704067200000,
            "high": 105,
        }
    ])

    with pytest.raises(ValueError):
        trade_history.update_open_signals("BTCUSDT", candles)


@pytest.mark.parametrize(
    ("high", "low"),
    [
        (float("nan"), 99),
        (float("inf"), 99),
        (103, float("nan")),
        (103, float("-inf")),
        (-103, -105),
        (98, 99),
        ("invalid", 99),
        (103, "invalid"),
    ],
)
def test_update_signals_rejects_invalid_candle_prices(
    tmp_path, monkeypatch, high, low
):
    prepare_open_signal("BUY")

    candles = pd.DataFrame([
        {
            "time": 1704067200000,
            "high": high,
            "low": low,
        }
    ])

    with pytest.raises(ValueError):
        trade_history.update_open_signals("BTCUSDT", candles)


def test_get_stats_empty_database(test_db):

    stats = trade_history.get_stats()

    assert stats == {
        "total": 0,
        "tp": 0,
        "sl": 0,
        "open": 0,
        "closed": 0,
        "winrate": 0.0,
    }


def test_get_stats_counts_trades_correctly(test_db):

    tp_id = trade_history.record_signal(
        "BTCUSDT", "BUY", 100, 98, 104, 2
    )
    sl_id = trade_history.record_signal(
        "ETHUSDT", "BUY", 100, 98, 104, 2
    )
    trade_history.record_signal(
        "SOLUSDT", "BUY", 100, 98, 104, 2
    )

    with trade_history.get_connection() as conn:
        conn.execute(
            "UPDATE signals SET status = 'CLOSED', result = 'TP' WHERE id = ?",
            (tp_id,)
        )
        conn.execute(
            "UPDATE signals SET status = 'CLOSED', result = 'SL' WHERE id = ?",
            (sl_id,)
        )

    stats = trade_history.get_stats()

    assert stats == {
        "total": 3,
        "tp": 1,
        "sl": 1,
        "open": 1,
        "closed": 2,
        "winrate": 50.0,
    }


def test_get_recent_returns_newest_first(test_db):
    first_id = trade_history.record_signal(
        "BTCUSDT", "BUY", 100, 98, 104, 2
    )
    second_id = trade_history.record_signal(
        "ETHUSDT", "BUY", 100, 98, 104, 2
    )
    third_id = trade_history.record_signal(
        "SOLUSDT", "BUY", 100, 98, 104, 2
    )

    rows = trade_history.get_recent(limit=10)

    assert len(rows) == 3
    assert [row[0] for row in rows] == [
        third_id,
        second_id,
        first_id,
    ]


def test_get_recent_respects_limit(test_db):
    trade_history.record_signal(
        "BTCUSDT", "BUY", 100, 98, 104, 2
    )
    trade_history.record_signal(
        "ETHUSDT", "BUY", 100, 98, 104, 2
    )
    trade_history.record_signal(
        "SOLUSDT", "BUY", 100, 98, 104, 2
    )

    rows = trade_history.get_recent(limit=2)

    assert len(rows) == 2


def test_get_recent_empty_database(test_db):
    rows = trade_history.get_recent()

    assert rows == []
