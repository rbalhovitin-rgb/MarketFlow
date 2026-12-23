import time
import pandas as pd

from exchange import Exchange
from indicators import add_ema, add_rsi


# Параметры исторического теста
COINS_LIMIT = 20
MIN_TURNOVER = 5_000_000
MAX_SPREAD_PERCENT = 0.3
HISTORY_MONTHS = 6
PAGE_LIMIT = 1000

STOP_LOSS_PERCENT = 0.02
TAKE_PROFIT_PERCENT = 0.04
FEE = 0.001
SLIPPAGE = 0.0005
HORIZONS = [5, 10, 20]

HOUR_MS = 60 * 60 * 1000
FOUR_HOURS_MS = 4 * HOUR_MS
DAY_MS = 24 * HOUR_MS


def fetch_history(exchange, symbol, interval, duration_ms, months=HISTORY_MONTHS):
    """Загружает историю Bybit частями, двигаясь от новых свечей к старым."""
    end_ms = int(time.time() * 1000)
    start_limit_ms = end_ms - int(months * 30.4375 * DAY_MS)
    all_rows = []
    cursor_end = end_ms
    previous_oldest = None

    while cursor_end > start_limit_ms:
        response = exchange.session.get_kline(
            category="spot",
            symbol=symbol,
            interval=interval,
            limit=PAGE_LIMIT,
            end=cursor_end
        )
        rows = response.get("result", {}).get("list", [])
        if not rows:
            break

        all_rows.extend(rows)
        oldest = min(int(row[0]) for row in rows)

        # Защита от повторения одной и той же страницы.
        if previous_oldest is not None and oldest >= previous_oldest:
            break
        previous_oldest = oldest

        if oldest <= start_limit_ms:
            break

        cursor_end = oldest - 1
        time.sleep(0.12)

    if not all_rows:
        raise ValueError(f"{symbol}: Bybit не вернул исторические свечи")

    df = pd.DataFrame(
        all_rows,
        columns=["time", "open", "high", "low", "close", "volume", "turnover"]
    )
    df["time"] = df["time"].astype("int64")
    for col in ["open", "high", "low", "close", "volume", "turnover"]:
        df[col] = df[col].astype(float)

    df = (
        df.drop_duplicates(subset=["time"])
          .sort_values("time")
          .reset_index(drop=True)
    )

    now_ms = int(time.time() * 1000)
    df = df[df["time"] + duration_ms <= now_ms].copy().reset_index(drop=True)

    if len(df) < 150:
        raise ValueError(f"{symbol}: получено слишком мало закрытых свечей: {len(df)}")

    return df


def prepare_data(exchange, symbol, interval, duration_ms):
    df = fetch_history(exchange, symbol, interval, duration_ms)
    df = add_ema(df)
    df = add_rsi(df)
    df = df.dropna(subset=["EMA20", "EMA50", "RSI"]).copy()
    return df.reset_index(drop=True)


def add_four_hour_confirmation(df_1h, df_4h):
    hourly = df_1h.copy()
    four_hour = df_4h.copy()

    hourly["available_at"] = hourly["time"] + HOUR_MS
    four_hour["available_at"] = four_hour["time"] + FOUR_HOURS_MS

    four_hour["trend_4h"] = "SIDEWAYS"
    four_hour.loc[four_hour["EMA20"] > four_hour["EMA50"], "trend_4h"] = "UP"
    four_hour.loc[four_hour["EMA20"] < four_hour["EMA50"], "trend_4h"] = "DOWN"

    merged = pd.merge_asof(
        hourly.sort_values("available_at"),
        four_hour[["available_at", "trend_4h"]].sort_values("available_at"),
        on="available_at",
        direction="backward"
    )
    return merged.reset_index(drop=True)


def find_buy_signals(df, use_4h_filter):
    buy_1h = (
        (df["EMA20"] > df["EMA50"])
        & (df["RSI"] > 50)
        & (df["RSI"] < 70)
        & (df["close"] > df["EMA20"])
    )
    if use_4h_filter:
        buy_1h &= df["trend_4h"] == "UP"
    return list(df.index[buy_1h])


def simulate_trade(df, signal_index, horizon):
    entry_index = signal_index + 1
    if entry_index >= len(df):
        return None

    raw_entry = float(df.iloc[entry_index]["open"])
    if raw_entry <= 0:
        return None

    entry = raw_entry * (1 + SLIPPAGE)
    stop = entry * (1 - STOP_LOSS_PERCENT)
    target = entry * (1 + TAKE_PROFIT_PERCENT)
    last_index = min(entry_index + horizon - 1, len(df) - 1)

    exit_price = None
    reason = None
    exit_index = None

    for idx in range(entry_index, last_index + 1):
        candle = df.iloc[idx]
        candle_open = float(candle["open"])
        low = float(candle["low"])
        high = float(candle["high"])

        if candle_open <= stop:
            exit_price, reason, exit_index = candle_open, "SL_GAP", idx
            break
        if low <= stop:
            exit_price, reason, exit_index = stop, "SL", idx
            break
        if high >= target:
            exit_price, reason, exit_index = target, "TP", idx
            break

    if exit_price is None:
        exit_index = last_index
        exit_price = float(df.iloc[last_index]["close"])
        reason = "TIME"

    executed_exit = exit_price * (1 - SLIPPAGE)
    net_return = ((executed_exit / entry) * (1 - FEE) ** 2 - 1) * 100
    return {"exit_index": exit_index, "return_percent": net_return, "reason": reason}


def test_period(df, signal_indexes, horizon):
    trades = []
    next_entry = 0

    for signal_idx in signal_indexes:
        entry_idx = signal_idx + 1
        if entry_idx < next_entry:
            continue
        trade = simulate_trade(df, signal_idx, horizon)
        if trade is None:
            continue
        trades.append(trade)
        next_entry = trade["exit_index"] + 1

    returns = [t["return_percent"] for t in trades]
    equity = peak = 1.0
    max_dd = 0.0
    for value in returns:
        equity *= 1 + value / 100
        peak = max(peak, equity)
        if peak:
            max_dd = max(max_dd, (peak - equity) / peak * 100)

    wins = sum(x > 0 for x in returns)
    return {
        "trades": len(trades),
        "wins": wins,
        "losses": sum(x < 0 for x in returns),
        "win_rate": wins / len(trades) * 100 if trades else 0.0,
        "average": sum(returns) / len(returns) if returns else 0.0,
        "total": (equity - 1) * 100,
        "max_drawdown": max_dd,
    }


def evaluate_segment(df_1h, merged, start, end, horizon, use_4h):
    # Отдельный срез гарантирует, что сделка не пересечёт границу периода.
    part = df_1h.iloc[start:end].copy().reset_index(drop=True)
    signals_full = find_buy_signals(merged, use_4h)
    local_signals = [i - start for i in signals_full if start <= i < end - 1]
    return test_period(part, local_signals, horizon), len(local_signals)


def backtest_coin(exchange, symbol):
    df_1h = prepare_data(exchange, symbol, "60", HOUR_MS)
    df_4h = prepare_data(exchange, symbol, "240", FOUR_HOURS_MS)
    merged = add_four_hour_confirmation(df_1h, df_4h)

    split = int(len(df_1h) * 0.70)
    if split < 100 or len(df_1h) - split < 50:
        raise ValueError(f"{symbol}: недостаточно данных для разделения 70/30")

    output = {"symbol": symbol, "candles_1h": len(df_1h), "split": split, "results": {}}
    for period, (start, end) in {
        "TRAIN_70": (0, split),
        "TEST_30": (split, len(df_1h)),
    }.items():
        output["results"][period] = {}
        for variant, use_4h in [("1H_ONLY", False), ("1H_PLUS_4H", True)]:
            output["results"][period][variant] = {}
            for horizon in HORIZONS:
                stats, signal_count = evaluate_segment(
                    df_1h, merged, start, end, horizon, use_4h
                )
                stats["signals"] = signal_count
                output["results"][period][variant][horizon] = stats
    return output


def print_report(results):
    print("\n" + "=" * 115)
    print(f"ИСТОРИЯ: около {HISTORY_MONTHS} месяцев | разделение 70% / 30%")
    print(f"SL {STOP_LOSS_PERCENT:.1%} | TP {TAKE_PROFIT_PERCENT:.1%} | "
          f"комиссия {FEE:.2%} за сторону | проскальзывание {SLIPPAGE:.2%} за сторону")
    print("=" * 115)

    for period in ["TRAIN_70", "TEST_30"]:
        print(f"\nПЕРИОД: {period}")
        for variant in ["1H_ONLY", "1H_PLUS_4H"]:
            print(f"\nВАРИАНТ: {variant}")
            for horizon in HORIZONS:
                trades = wins = 0
                weighted_avg = 0.0
                total_returns = []
                print(f"\nГоризонт {horizon} часов")
                print(f"{'Монета':<12}{'Свечи 1H':>10}{'Сигналы':>10}{'Сделки':>9}"
                      f"{'Win rate':>11}{'Средний %':>12}{'Итог %':>11}{'Просадка %':>13}")
                for item in results:
                    stats = item["results"][period][variant][horizon]
                    print(f"{item['symbol']:<12}{item['candles_1h']:>10}"
                          f"{stats['signals']:>10}{stats['trades']:>9}"
                          f"{stats['win_rate']:>10.2f}%{stats['average']:>11.3f}%"
                          f"{stats['total']:>10.2f}%{stats['max_drawdown']:>12.2f}%")
                    trades += stats["trades"]
                    wins += stats["wins"]
                    weighted_avg += stats["average"] * stats["trades"]
                if trades:
                    print(f"ИТОГО сделок: {trades} | прибыльных: {wins} | "
                          f"win rate: {wins / trades * 100:.2f}% | "
                          f"средняя сделка: {weighted_avg / trades:.3f}%")
                else:
                    print("Завершённых сделок нет.")


def main():
    exchange = Exchange()
    print(f"\nЗагружаем до {HISTORY_MONTHS} месяцев истории Bybit SPOT...")
    coins = exchange.get_top_spot_symbols(
        limit=COINS_LIMIT,
        min_turnover=MIN_TURNOVER,
        max_spread_percent=MAX_SPREAD_PERCENT
    )
    if not coins:
        print("Подходящие монеты не найдены.")
        return

    print(f"Монет для проверки: {len(coins)}")
    results = []
    for number, coin in enumerate(coins, start=1):
        symbol = coin["symbol"]
        print(f"[{number}/{len(coins)}] Загружаем и проверяем {symbol}...")
        try:
            item = backtest_coin(exchange, symbol)
            results.append(item)
            print(f"  Часовых свечей загружено: {item['candles_1h']}")
        except Exception as exc:
            print(f"  Пропуск {symbol}: {exc}")
        time.sleep(0.2)

    if results:
        print_report(results)
    else:
        print("Не удалось получить данные ни по одной монете.")

    print("\nТест завершён. Реальные и виртуальные сделки не совершались.")
    print("Важно: это отдельные тесты монет, не единый портфель; текущий список монет может создавать смещение отбора.")


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print(f"\nОшибка тестирования: {error}")
