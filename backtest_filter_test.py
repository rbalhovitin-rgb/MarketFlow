"""
Сравнение заранее заданных фильтров для стратегии Bybit SPOT.
Подбор проводится только на TRAIN_70. TEST_30 используется только
для проверки выбранного на TRAIN варианта. Ордеров не выставляет.
Запуск: python backtest_filter_test.py
"""
import time

from exchange import Exchange
import backtest_diagnostics as base

FILTERS = {
    "BASE": lambda d: d.index.isin(base.get_signals(d, False)),
    "ADX_15_25": lambda d: d["ADX14"].between(15, 25),
    "RSI_50_65": lambda d: d["RSI"].between(50, 65),
    "VOL_0.5_1.5": lambda d: d["VOL_RATIO"].between(0.5, 1.5),
    "ADX_RSI": lambda d: d["ADX14"].between(15, 25) & d["RSI"].between(50, 65),
    "ADX_VOL": lambda d: d["ADX14"].between(15, 25) & d["VOL_RATIO"].between(0.5, 1.5),
    "RSI_VOL": lambda d: d["RSI"].between(50, 65) & d["VOL_RATIO"].between(0.5, 1.5),
    "ADX_RSI_VOL": lambda d: (
        d["ADX14"].between(15, 25)
        & d["RSI"].between(50, 65)
        & d["VOL_RATIO"].between(0.5, 1.5)
    ),
}

def get_filter_signals(df, name):
    # Каждый фильтр применяется поверх исходного BUY-сигнала.
    base_mask = (
        (df["EMA20"] > df["EMA50"])
        & (df["RSI"] > 50) & (df["RSI"] < 70)
        & (df["close"] > df["EMA20"])
    )
    extra = FILTERS[name](df)
    mask = base_mask & extra
    mask &= df[["ADX14", "ATR_PCT", "VOL_RATIO"]].notna().all(axis=1)
    return list(df.index[mask])

def collect_period(trades_by_coin, horizon):
    trades = []
    for item in trades_by_coin:
        trades.extend(item[horizon])
    return base.summarize(trades)

def main():
    exchange = Exchange()
    print("Сравнение фильтров. TRAIN_70 — подбор, TEST_30 — независимая проверка.")
    coins = exchange.get_top_spot_symbols(
        limit=base.COINS_LIMIT,
        min_turnover=base.MIN_TURNOVER,
        max_spread_percent=base.MAX_SPREAD_PERCENT
    )
    coins = [c for c in coins if base.is_suitable_symbol(c["symbol"])]
    print(f"Монет для проверки: {len(coins)}")

    results = {name: {"TRAIN_70": [], "TEST_30": []} for name in FILTERS}
    for n, coin in enumerate(coins, 1):
        symbol = coin["symbol"]
        print(f"\n[{n}/{len(coins)}] {symbol}")
        try:
            d1 = base.add_features(base.fetch_history(exchange, symbol, "60", base.HOUR_MS))
            d4 = base.add_features(base.fetch_history(exchange, symbol, "240", base.FOUR_HOURS_MS))
            df = base.attach_4h_trend(d1, d4)
            split = int(len(df) * 0.70)

            for name in FILTERS:
                signals = get_filter_signals(df, name)
                for period, start, end in (("TRAIN_70", 0, split), ("TEST_30", split, len(df))):
                    per_coin = {}
                    for h in base.HORIZONS:
                        trades, signal_count = base.run_period(df, signals, start, end, h)
                        per_coin[h] = trades
                    results[name][period].append(per_coin)

            print(f"  Свечей 1H: {len(df)}; готово.")
        except Exception as exc:
            print(f"  ОШИБКА: {exc}")
        time.sleep(0.2)

    if not any(results[name]["TRAIN_70"] for name in FILTERS):
        print("Нет данных для сравнения.")
        return

    print("\n" + "=" * 112)
    print("ТАБЛИЦА TRAIN_70 — ИСПОЛЬЗУЕТСЯ ДЛЯ ВЫБОРА КАНДИДАТА")
    train_scores = {}
    for name in FILTERS:
        for h in base.HORIZONS:
            s = collect_period(results[name]["TRAIN_70"], h)
            train_scores[(name, h)] = s
            print(f"{name:13} {h:>2}ч | сделок={s['n']:>5} | win={s['win_rate']:>6.2f}% "
                  f"| средняя={s['avg']:>7.3f}% | avg win={s['avg_win']:>6.3f}% "
                  f"| avg loss={s['avg_loss']:>7.3f}%")

    # Для каждого горизонта выбираем лучший результат TRAIN_70,
    # но только если есть не менее 100 сделок. Иначе считаем данных недостаточно.
    chosen = {}
    for h in base.HORIZONS:
        eligible = [
            (s["avg"], name, s["n"])
            for name in FILTERS
            if (s := train_scores[(name, h)])["n"] >= 100
        ]
        if eligible:
            eligible.sort(reverse=True)
            chosen[h] = eligible[0][1]

    print("\n" + "=" * 112)
    print("НЕЗАВИСИМАЯ ПРОВЕРКА TEST_30 — ПАРАМЕТРЫ УЖЕ ЗАФИКСИРОВАНЫ ПО TRAIN_70")
    if not chosen:
        print("Ни один вариант не набрал 100 сделок на обучающем периоде.")
    for h in base.HORIZONS:
        if h not in chosen:
            print(f"{h:>2}ч | Нет кандидата с минимум 100 сделками на TRAIN_70.")
            continue
        name = chosen[h]
        s = collect_period(results[name]["TEST_30"], h)
        print(f"{h:>2}ч | выбран на TRAIN: {name:13} | TEST сделок={s['n']:>5} "
              f"| win={s['win_rate']:>6.2f}% | средняя={s['avg']:>7.3f}% "
              f"| avg win={s['avg_win']:>6.3f}% | avg loss={s['avg_loss']:>7.3f}%")

    print("\nВАЖНО:")
    print("- Выбор лучшего фильтра на TRAIN всё равно может переобучиться из-за сравнения вариантов.")
    print("- Если результат TEST_30 отрицательный, стратегия не готова к торговле.")
    print("- Даже положительный TEST_30 не доказывает прибыльность: нужен новый временной тест.")
    print("- Это набор независимых тестов по монетам, а не общая портфельная симуляция.")
    print("- Реальные и виртуальные ордера не выставлялись.")

if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"\nКРИТИЧЕСКАЯ ОШИБКА: {exc}")
