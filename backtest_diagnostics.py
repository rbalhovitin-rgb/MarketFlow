"""
Диагностика текущей стратегии Bybit SPOT.
Не выставляет ордера и не изменяет основной бот/виртуальный кошелёк.

Запуск:
    python backtest_diagnostics.py

Что делает:
- берёт ликвидные USDT spot-пары;
- исключает стейблкоины и leveraged-токены;
- загружает до 6 месяцев 1H/4H свечей;
- проверяет текущий BUY-сигнал на горизонтах 5/10/20 часов;
- учитывает комиссию 0.10% и проскальзывание 0.05% на сторону;
- делит историю по времени 70/30;
- показывает причины закрытия, среднюю прибыль/убыток;
- группирует сделки по рыночным признакам (ADX, ATR%, RSI, объём);
- сравнивает тестовый период с простым buy-and-hold ориентиром.

Важно:
Это исследовательский тест отдельных монет, не полноценный общий портфель.
Список монет формируется по текущей ликвидности и может иметь survivorship bias.
"""
import time
import math
import pandas as pd

from exchange import Exchange
from indicators import add_ema, add_rsi

COINS_LIMIT = 20
MIN_TURNOVER = 5_000_000
MAX_SPREAD_PERCENT = 0.30
HISTORY_MONTHS = 6
PAGE_LIMIT = 1000

STOP_LOSS_PERCENT = 0.02
TAKE_PROFIT_PERCENT = 0.04
FEE = 0.001
SLIPPAGE = 0.0005
HORIZONS = (5, 10, 20)

HOUR_MS = 60 * 60 * 1000
FOUR_HOURS_MS = 4 * HOUR_MS
DAY_MS = 24 * HOUR_MS

# Распространённые стейблкоины и токены, цена которых привязана к другой монете.
STABLE_BASES = {
    "USDT", "USDC", "USDE", "DAI", "FDUSD", "TUSD", "USDP",
    "PYUSD", "BUSD", "RLUSD", "USDD", "EUR", "EURC", "USTC", "USD1",
}
LEVERAGED_SUFFIXES = ("2L", "2S", "3L", "3S", "5L", "5S", "BULL", "BEAR")


def is_suitable_symbol(symbol):
    if not symbol.endswith("USDT"):
        return False
    base = symbol[:-4]
    if base in STABLE_BASES:
        return False
    if base.endswith(LEVERAGED_SUFFIXES):
        return False
    return True


def fetch_history(exchange, symbol, interval, duration_ms):
    end_ms = int(time.time() * 1000)
    start_ms = end_ms - int(HISTORY_MONTHS * 30.4375 * DAY_MS)
    cursor_end = end_ms
    rows_all = []
    previous_oldest = None

    while cursor_end > start_ms:
        response = exchange.session.get_kline(
            category="spot", symbol=symbol, interval=interval,
            limit=PAGE_LIMIT, end=cursor_end
        )
        rows = response.get("result", {}).get("list", [])
        if not rows:
            break
        rows_all.extend(rows)
        oldest = min(int(row[0]) for row in rows)
        if previous_oldest is not None and oldest >= previous_oldest:
            break
        previous_oldest = oldest
        if oldest <= start_ms:
            break
        cursor_end = oldest - 1
        time.sleep(0.12)

    if not rows_all:
        raise ValueError(f"{symbol}: Bybit не вернул историю")

    df = pd.DataFrame(
        rows_all,
        columns=["time", "open", "high", "low", "close", "volume", "turnover"]
    )
    df["time"] = df["time"].astype("int64")
    for col in ["open", "high", "low", "close", "volume", "turnover"]:
        df[col] = df[col].astype(float)
    df = (df.drop_duplicates("time").sort_values("time")
            .reset_index(drop=True))
    now_ms = int(time.time() * 1000)
    df = df[df["time"] + duration_ms <= now_ms].copy().reset_index(drop=True)
    if len(df) < 200:
        raise ValueError(f"{symbol}: мало закрытых свечей ({len(df)})")
    return df


def add_features(df):
    out = add_ema(df.copy())
    out = add_rsi(out)
    high = out["high"]
    low = out["low"]
    close = out["close"]
    prev_close = close.shift(1)

    tr = pd.concat([
        high - low,
        (high - prev_close).abs(),
        (low - prev_close).abs()
    ], axis=1).max(axis=1)
    out["ATR14"] = tr.rolling(14).mean()
    out["ATR_PCT"] = out["ATR14"] / close * 100

    up = high.diff()
    down = -low.diff()
    plus_dm = up.where((up > down) & (up > 0), 0.0)
    minus_dm = down.where((down > up) & (down > 0), 0.0)
    atr = tr.rolling(14).mean()
    plus_di = 100 * plus_dm.rolling(14).mean() / atr.replace(0, float("nan"))
    minus_di = 100 * minus_dm.rolling(14).mean() / atr.replace(0, float("nan"))
    dx = 100 * (plus_di - minus_di).abs() / (plus_di + minus_di).replace(0, float("nan"))
    out["ADX14"] = dx.rolling(14).mean()

    out["EMA_GAP_PCT"] = (out["EMA20"] - out["EMA50"]) / close * 100
    out["VOL_RATIO"] = out["volume"] / out["volume"].rolling(20).mean()
    return out


def attach_4h_trend(df1, df4):
    a = df1.copy()
    b = df4.copy()
    a["available_at"] = a["time"] + HOUR_MS
    b["available_at"] = b["time"] + FOUR_HOURS_MS
    b["TREND4H"] = "SIDEWAYS"
    b.loc[b["EMA20"] > b["EMA50"], "TREND4H"] = "UP"
    b.loc[b["EMA20"] < b["EMA50"], "TREND4H"] = "DOWN"
    b = b[["available_at", "TREND4H"]].sort_values("available_at")
    a = pd.merge_asof(
        a.sort_values("available_at"), b,
        on="available_at", direction="backward"
    )
    a["TREND4H"] = a["TREND4H"].fillna("UNKNOWN")
    return a.reset_index(drop=True)


def get_signals(df, use_4h):
    mask = (
        (df["EMA20"] > df["EMA50"]) &
        (df["RSI"] > 50) & (df["RSI"] < 70) &
        (df["close"] > df["EMA20"])
    )
    if use_4h:
        mask &= df["TREND4H"] == "UP"
    # Не анализируем строки с нерассчитанными признаками.
    mask &= df[["ADX14", "ATR_PCT", "VOL_RATIO"]].notna().all(axis=1)
    return list(df.index[mask])


def simulate_one(df, signal_i, horizon):
    entry_i = signal_i + 1
    if entry_i >= len(df):
        return None
    raw_entry = float(df.iloc[entry_i]["open"])
    if raw_entry <= 0:
        return None
    entry = raw_entry * (1 + SLIPPAGE)
    stop = entry * (1 - STOP_LOSS_PERCENT)
    target = entry * (1 + TAKE_PROFIT_PERCENT)
    last_i = min(entry_i + horizon - 1, len(df) - 1)
    exit_price, reason, exit_i = None, None, None

    for i in range(entry_i, last_i + 1):
        candle = df.iloc[i]
        op, lo, hi = float(candle["open"]), float(candle["low"]), float(candle["high"])
        # Консервативное правило: при гэпе стоп исполняется по цене открытия.
        if op <= stop:
            exit_price, reason, exit_i = op, "SL_GAP", i
            break
        # Если в одной свече затронуты SL и TP, считаем, что первым сработал SL.
        if lo <= stop:
            exit_price, reason, exit_i = stop, "SL", i
            break
        if hi >= target:
            exit_price, reason, exit_i = target, "TP", i
            break

    if exit_price is None:
        exit_i = last_i
        exit_price = float(df.iloc[last_i]["close"])
        reason = "TIME"

    executed_exit = exit_price * (1 - SLIPPAGE)
    ret = ((executed_exit / entry) * (1 - FEE) ** 2 - 1) * 100
    signal = df.iloc[signal_i]
    entry_time = int(df.iloc[entry_i]["time"])
    exit_time = int(df.iloc[exit_i]["time"]) + HOUR_MS

    # ???????? ?????? ???????? ??????? ????? ???????? ??????
    # ????????????? ??????? ?????. ????? ?????? ?? ????????:
    # ?? ????????? ??? ??????? ? ???? ? ?????????? ????????.
    mark_prices = []
    for mark_i in range(entry_i, exit_i):
        mark_candle = df.iloc[mark_i]
        mark_prices.append({
            "time": int(mark_candle["time"]) + HOUR_MS,
            "price": float(mark_candle["close"]),
        })

    return {
        "signal_time": int(signal["time"]),
        "entry_time": entry_time,
        "exit_time": exit_time,
        "entry_price": entry,
        "mark_prices": mark_prices,
        "return_pct": ret,
        "reason": reason,
        "rsi": float(signal["RSI"]),
        "adx": float(signal["ADX14"]),
        "atr_pct": float(signal["ATR_PCT"]),
        "vol_ratio": float(signal["VOL_RATIO"]),
        "ema_gap_pct": float(signal["EMA_GAP_PCT"]),
        "trend4h": str(signal.get("TREND4H", "NA")),
    }


def run_period(df, signal_indices, start, end, horizon):
    # Берём только сделки, полностью находящиеся внутри оцениваемого периода.
    part = df.iloc[start:end].reset_index(drop=True)
    local = [i - start for i in signal_indices if start <= i < end - 1]
    trades = []
    next_entry = 0
    for si in local:
        if si + 1 < next_entry:
            continue
        trade = simulate_one(part, si, horizon)
        if trade:
            trades.append(trade)
            # Время сигнала/входа/выхода не даёт пересекать позиции в одной монете.
            next_entry = min(len(part), (trade["exit_time"] - int(part.iloc[0]["time"])) // HOUR_MS)
    return trades, len(local)


def summarize(trades):
    if not trades:
        return {"n": 0, "wins": 0, "win_rate": 0.0, "avg": 0.0,
                "avg_win": 0.0, "avg_loss": 0.0, "sl": 0, "tp": 0, "time": 0}
    vals = [t["return_pct"] for t in trades]
    winners = [x for x in vals if x > 0]
    losers = [x for x in vals if x <= 0]
    return {
        "n": len(vals), "wins": len(winners),
        "win_rate": len(winners) / len(vals) * 100,
        "avg": sum(vals) / len(vals),
        "avg_win": sum(winners) / len(winners) if winners else 0.0,
        "avg_loss": sum(losers) / len(losers) if losers else 0.0,
        "sl": sum(t["reason"].startswith("SL") for t in trades),
        "tp": sum(t["reason"] == "TP" for t in trades),
        "time": sum(t["reason"] == "TIME" for t in trades),
    }


def bucket_report(trades, field, edges, labels):
    print(f"\nРазбивка по {field}:")
    for lo, hi, label in zip(edges[:-1], edges[1:], labels):
        group = [t for t in trades if lo <= t[field] < hi]
        s = summarize(group)
        print(f"  {label:<15} сделок={s['n']:>4} | win={s['win_rate']:>6.2f}% | "
              f"средняя={s['avg']:>7.3f}% | SL={s['sl']:>4} TP={s['tp']:>4} TIME={s['time']:>4}")


def buy_hold_return(df):
    if len(df) < 2:
        return 0.0
    buy = float(df.iloc[0]["open"]) * (1 + SLIPPAGE)
    sell = float(df.iloc[-1]["close"]) * (1 - SLIPPAGE)
    return ((sell / buy) * (1 - FEE) ** 2 - 1) * 100


def analyse_coin(symbol, df1, df4):
    merged = attach_4h_trend(df1, df4)
    split = int(len(merged) * 0.70)
    output = {"symbol": symbol, "results": {}}
    for variant, use4 in [("1H_ONLY", False), ("1H_PLUS_4H", True)]:
        signals = get_signals(merged, use4)
        for period, start, end in [("TRAIN_70", 0, split), ("TEST_30", split, len(merged))]:
            for horizon in HORIZONS:
                trades, signal_count = run_period(merged, signals, start, end, horizon)
                output["results"][(variant, period, horizon)] = (trades, signal_count)
    output["buy_hold_test"] = buy_hold_return(merged.iloc[split:])
    return output


def main():
    exchange = Exchange()
    print(f"Загружаем до {HISTORY_MONTHS} месяцев истории. Стейблкоины исключены.")
    coins = exchange.get_top_spot_symbols(
        limit=COINS_LIMIT, min_turnover=MIN_TURNOVER,
        max_spread_percent=MAX_SPREAD_PERCENT
    )
    coins = [c for c in coins if is_suitable_symbol(c["symbol"])]
    print(f"Подходящих монет: {len(coins)}")
    all_results = []

    for n, coin in enumerate(coins, 1):
        symbol = coin["symbol"]
        print(f"\n[{n}/{len(coins)}] {symbol}")
        try:
            d1 = add_features(fetch_history(exchange, symbol, "60", HOUR_MS))
            d4 = add_features(fetch_history(exchange, symbol, "240", FOUR_HOURS_MS))
            item = analyse_coin(symbol, d1, d4)
            all_results.append(item)
            print(f"  1H свечей: {len(d1)} | buy&hold TEST_30: {item['buy_hold_test']:.2f}%")
            for variant in ("1H_ONLY", "1H_PLUS_4H"):
                for h in HORIZONS:
                    trades, sigs = item["results"][(variant, "TEST_30", h)]
                    s = summarize(trades)
                    print(f"  {variant:11} {h:>2}ч | сигналов={sigs:>4} | сделок={s['n']:>4} "
                          f"| win={s['win_rate']:>5.1f}% | средняя={s['avg']:>7.3f}% "
                          f"| avg_win={s['avg_win']:>7.3f}% | avg_loss={s['avg_loss']:>7.3f}% "
                          f"| SL={s['sl']} TP={s['tp']} TIME={s['time']}")
        except Exception as exc:
            print(f"  ОШИБКА: {exc}")
        time.sleep(0.2)

    if not all_results:
        print("Нет результатов для анализа.")
        return

    print("\n" + "=" * 105)
    print("СВОДКА НЕЗАВИСИМОГО ПЕРИОДА TEST_30")
    for variant in ("1H_ONLY", "1H_PLUS_4H"):
        for h in HORIZONS:
            trades_all = []
            for item in all_results:
                trades_all.extend(item["results"][(variant, "TEST_30", h)][0])
            s = summarize(trades_all)
            print(f"{variant:11} {h:>2}ч | сделок={s['n']:>5} | win={s['win_rate']:>6.2f}% "
                  f"| средняя={s['avg']:>7.3f}% | средняя прибыль={s['avg_win']:>7.3f}% "
                  f"| средний убыток={s['avg_loss']:>7.3f}% | SL={s['sl']} TP={s['tp']} TIME={s['time']}")

    # Диагностика признаков на более длинном горизонте, без подбора порогов по TEST.
    diagnostic_trades = []
    for item in all_results:
        diagnostic_trades.extend(item["results"][("1H_ONLY", "TEST_30", 10)][0])
    if diagnostic_trades:
        print("\nДИАГНОСТИКА СДЕЛОК TEST_30, вариант 1H_ONLY, горизонт 10ч")
        bucket_report(diagnostic_trades, "adx", [0, 15, 20, 25, 1000],
                      ["ADX <15", "15-20", "20-25", ">=25"])
        bucket_report(diagnostic_trades, "atr_pct", [0, 0.5, 1, 2, 1000],
                      ["ATR <0.5%", "0.5-1%", "1-2%", ">=2%"])
        bucket_report(diagnostic_trades, "rsi", [0, 55, 60, 65, 70, 100],
                      ["RSI <55", "55-60", "60-65", "65-70", ">=70"])
        bucket_report(diagnostic_trades, "vol_ratio", [0, 0.5, 1, 1.5, 2, 1000],
                      ["<0.5x", "0.5-1x", "1-1.5x", "1.5-2x", ">=2x"])

    print("\nГотово. Реальные/виртуальные ордера не выставлялись.")
    print("Не выбирайте параметры по TEST_30: используйте его только как независимую проверку.")
    print("Buy&hold дан отдельно по каждой монете; это не портфельная симуляция.")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"\nКРИТИЧЕСКАЯ ОШИБКА: {exc}")
