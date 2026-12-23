
import sqlite3
import os
from datetime import datetime, timezone

import pandas as pd


DB_FOLDER = "data"
DB_NAME = os.path.join(DB_FOLDER, "trade_history.db")


def get_connection():
    os.makedirs(DB_FOLDER, exist_ok=True)
    return sqlite3.connect(DB_NAME)


def init_db():
    """Создаёт таблицу виртуальных сделок."""
    with get_connection() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS signals (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                symbol TEXT NOT NULL,
                signal TEXT NOT NULL,
                entry REAL NOT NULL,
                sl REAL NOT NULL,
                tp REAL NOT NULL,
                rr REAL,
                status TEXT DEFAULT 'OPEN',
                result TEXT DEFAULT NULL,
                created_at TEXT NOT NULL,
                closed_at TEXT DEFAULT NULL
            )
        """)
        conn.commit()


def record_signal(symbol, signal, entry, sl, tp, rr):
    """Записывает новую виртуальную сделку."""

    if signal not in ("BUY", "SELL"):
        return None

    if any(value is None for value in (entry, sl, tp, rr)):
        return None

    entry = float(entry)
    sl = float(sl)
    tp = float(tp)
    rr = float(rr)

    if min(entry, sl, tp, rr) <= 0:
        return None

    # Проверяем правильность уровней.
    if signal == "BUY":
        if not (sl < entry < tp):
            return None
    else:
        if not (tp < entry < sl):
            return None

    with get_connection() as conn:
        existing = conn.execute("""
            SELECT id FROM signals
            WHERE symbol = ?
              AND signal = ?
              AND status = 'OPEN'
            ORDER BY id DESC
            LIMIT 1
        """, (symbol, signal)).fetchone()

        if existing:
            return existing[0]

        cursor = conn.execute("""
            INSERT INTO signals (
                symbol, signal, entry, sl, tp,
                rr, status, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, 'OPEN', ?)
        """, (
            symbol,
            signal,
            entry,
            sl,
            tp,
            rr,
            datetime.now(timezone.utc).isoformat()
        ))

        conn.commit()
        return cursor.lastrowid


def _to_utc_datetime(value):
    """Преобразует время в UTC."""

    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(
            value / 1000,
            tz=timezone.utc
        )

    parsed = pd.to_datetime(value, utc=True)
    return parsed.to_pydatetime()


def update_open_signals(symbol, candles):
    """
    Проверяет открытые сделки по завершённым свечам.

    candles — DataFrame со столбцами time, high, low.

    Если SL и TP достигнуты внутри одной свечи,
    результатом считается SL.
    """

    if candles is None or candles.empty:
        return []

    required = {"time", "high", "low"}

    if not required.issubset(candles.columns):
        raise ValueError(
            "Нужны столбцы time, high и low"
        )

    prepared = candles.copy()

    prepared["_candle_time"] = prepared["time"].apply(
        _to_utc_datetime
    )

    prepared["high"] = prepared["high"].astype(float)
    prepared["low"] = prepared["low"].astype(float)

    prepared = prepared.sort_values(
        "_candle_time"
    )

    closed_signals = []

    with get_connection() as conn:

        rows = conn.execute("""
            SELECT id, signal, sl, tp, created_at
            FROM signals
            WHERE symbol = ?
              AND status = 'OPEN'
            ORDER BY id
        """, (symbol,)).fetchall()

        for signal_id, signal, sl, tp, created_at in rows:

            created_time = _to_utc_datetime(created_at)

            # Свечи, начавшиеся до создания сделки,
            # не учитываем.
            trade_candles = prepared[
                prepared["_candle_time"] >= created_time
            ]

            result = None
            hit_time = None

            for _, candle in trade_candles.iterrows():

                high = float(candle["high"])
                low = float(candle["low"])

                if signal == "BUY":
                    sl_hit = low <= float(sl)
                    tp_hit = high >= float(tp)

                else:
                    sl_hit = high >= float(sl)
                    tp_hit = low <= float(tp)

                # Если за одну свечу достигнуты оба уровня,
                # выбираем более осторожный результат — SL.
                if sl_hit:
                    result = "SL"
                    hit_time = candle["_candle_time"]
                    break

                if tp_hit:
                    result = "TP"
                    hit_time = candle["_candle_time"]
                    break

            if result is not None:

                closed_at = hit_time.isoformat()

                conn.execute("""
                    UPDATE signals
                    SET status = 'CLOSED',
                        result = ?,
                        closed_at = ?
                    WHERE id = ?
                      AND status = 'OPEN'
                """, (
                    result,
                    closed_at,
                    signal_id
                ))

                closed_signals.append({
                    "id": signal_id,
                    "signal": signal,
                    "result": result,
                    "closed_at": closed_at
                })

        conn.commit()

    return closed_signals


def get_stats():
    """Возвращает статистику виртуальных сделок."""

    with get_connection() as conn:

        total = conn.execute(
            "SELECT COUNT(*) FROM signals"
        ).fetchone()[0]

        tp = conn.execute(
            "SELECT COUNT(*) FROM signals WHERE result = 'TP'"
        ).fetchone()[0]

        sl = conn.execute(
            "SELECT COUNT(*) FROM signals WHERE result = 'SL'"
        ).fetchone()[0]

        opened = conn.execute(
            "SELECT COUNT(*) FROM signals WHERE status = 'OPEN'"
        ).fetchone()[0]

    closed = tp + sl

    winrate = (
        tp / closed * 100
        if closed > 0
        else 0
    )

    return {
        "total": total,
        "tp": tp,
        "sl": sl,
        "open": opened,
        "closed": closed,
        "winrate": round(winrate, 2)
    }


def get_recent(limit=10):
    """Возвращает последние сделки."""

    with get_connection() as conn:

        rows = conn.execute("""
            SELECT
                id,
                symbol,
                signal,
                entry,
                sl,
                tp,
                status,
                result,
                created_at
            FROM signals
            ORDER BY id DESC
            LIMIT ?
        """, (int(limit),)).fetchall()

    return rows


if __name__ == "__main__":

    init_db()

    print("=" * 45)
    print("TRADE HISTORY")
    print("=" * 45)

    print("База данных создана.")
    print("Файл:", DB_NAME)
    print("Статистика:", get_stats())

    print("=" * 45)
