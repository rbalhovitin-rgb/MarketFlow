
import math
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
    """Проверяет и записывает новую виртуальную сделку."""

    if signal not in ("BUY", "SELL"):
        return None

    if not isinstance(symbol, str) or not symbol.strip():
        return None

    if any(value is None or isinstance(value, bool)
           for value in (entry, sl, tp, rr)):
        return None

    try:
        entry = float(entry)
        sl = float(sl)
        tp = float(tp)
        rr = float(rr)
    except (TypeError, ValueError, OverflowError):
        return None

    values = (entry, sl, tp, rr)

    if not all(math.isfinite(value) for value in values):
        return None

    if min(values) <= 0:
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
        """, (symbol.strip(), signal)).fetchone()

        if existing:
            return existing[0]

        cursor = conn.execute("""
            INSERT INTO signals (
                symbol, signal, entry, sl, tp,
                rr, status, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, 'OPEN', ?)
        """, (
            symbol.strip(),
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
        if not math.isfinite(value):
            raise ValueError("Некорректное время свечи")

        return datetime.fromtimestamp(
            value / 1000,
            tz=timezone.utc
        )

    try:
        parsed = pd.to_datetime(value, utc=True, errors="raise")
        return parsed.to_pydatetime()
    except (TypeError, ValueError, OverflowError):
        raise ValueError("Некорректное время свечи") from None


def update_open_signals(symbol, candles):
    """
    Проверяет открытые сделки по завершённым свечам.

    Проверяет структуру и корректность рыночных данных.
    Если SL и TP достигнуты внутри одной свечи,
    результатом считается SL.
    """

    if not isinstance(candles, pd.DataFrame):
        raise ValueError("Ожидается DataFrame со свечами")

    if candles.empty:
        return []

    required = {"time", "high", "low"}

    if not required.issubset(candles.columns):
        raise ValueError("Нужны столбцы time, high и low")

    prepared = candles.copy()

    # Проверяем время каждой свечи.
    try:
        prepared["_candle_time"] = prepared["time"].apply(
            _to_utc_datetime
        )
    except (TypeError, ValueError, OverflowError):
        raise ValueError("Некорректное время свечи") from None

    # Проверяем High и Low.
    try:
        prepared["high"] = pd.to_numeric(
            prepared["high"], errors="raise"
        )
        prepared["low"] = pd.to_numeric(
            prepared["low"], errors="raise"
        )
    except (TypeError, ValueError, OverflowError):
        raise ValueError("Некорректные цены свечей") from None

    for high, low in zip(prepared["high"], prepared["low"]):
        high = float(high)
        low = float(low)

        if (
            not math.isfinite(high)
            or not math.isfinite(low)
            or high <= 0
            or low <= 0
            or high < low
        ):
            raise ValueError("Обнаружены некорректные цены свечи")

    prepared = prepared.sort_values("_candle_time")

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

            # Не учитываем свечи, начавшиеся до создания сделки.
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

                elif signal == "SELL":
                    sl_hit = high >= float(sl)
                    tp_hit = low <= float(tp)

                else:
                    continue

                # При одновременном достижении SL и TP
                # выбираем более осторожный результат.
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

def get_stats():
    """Возвращает статистику виртуальных сделок."""

    with get_connection() as conn:
        row = conn.execute("""
            SELECT
                COUNT(*) AS total,
                SUM(CASE WHEN result = 'TP' THEN 1 ELSE 0 END) AS tp,
                SUM(CASE WHEN result = 'SL' THEN 1 ELSE 0 END) AS sl,
                SUM(CASE WHEN status = 'OPEN' THEN 1 ELSE 0 END) AS open_count,
                SUM(CASE WHEN status = 'CLOSED' THEN 1 ELSE 0 END) AS closed
            FROM signals
        """).fetchone()

    total, tp, sl, open_count, closed = row

    tp = tp or 0
    sl = sl or 0
    open_count = open_count or 0
    closed = closed or 0

    winrate = round(tp / closed * 100, 2) if closed else 0.0

    return {
        "total": total,
        "tp": tp,
        "sl": sl,
        "open": open_count,
        "closed": closed,
        "winrate": winrate,
    }

if __name__ == "__main__":

    init_db()

    print("=" * 45)
    print("TRADE HISTORY")
    print("=" * 45)

    print("База данных создана.")
    print("Файл:", DB_NAME)
    print("Статистика:", get_stats())

    print("=" * 45)
