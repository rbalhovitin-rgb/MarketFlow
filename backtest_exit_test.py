"""
Проверка разных Stop Loss / Take Profit для текущего BUY-сигнала.
Подбор параметров только на TRAIN_70, независимая оценка на TEST_30.
Не выставляет реальные или виртуальные ордера и не меняет базу портфеля.

Запуск из папки проекта:
    python -m py_compile backtest_exit_test.py
    python backtest_exit_test.py
"""
import time

from exchange import Exchange
import backtest_diagnostics as base

# Все значения — проценты от цены входа.
# В тесте учитываются комиссия 0.10% и проскальзывание 0.05% на сторону.
EXIT_VARIANTS = [
    (1.0, 1.0),
    (1.0, 1.5),
    (1.0, 2.0),
    (1.5, 1.5),
    (1.5, 2.0),
    (2.0, 2.0),
    (2.0, 3.0),
]
HORIZONS = (5, 10, 20)
MIN_TRAIN_TRADES = 100


def simulate_trade(df, signal_i, horizon, sl_pct, tp_pct):
    entry_i = signal_i + 1
    if entry_i >= len(df):
        return None

    raw_entry = float(df.iloc[entry_i]["open"])
    if raw_entry <= 0:
        return None

    entry = raw_entry * (1 + base.SLIPPAGE)
    stop = entry * (1 - sl_pct / 100)
    target = entry * (1 + tp_pct / 100)
    last_i = min(entry_i + horizon - 1, len(df) - 1)

    exit_price = None
    reason = None
    exit_i = None

    for i in range(entry_i, last_i + 1):
        candle = df.iloc[i]
        op = float(candle["open"])
        lo = float(candle["low"])
        hi = float(candle["high"])

        # При гэпе ниже стопа считаем исполнение по цене открытия.
        if op <= stop:
            exit_price, reason, exit_i = op, "SL_GAP", i
            break
        # Если за одну свечу задеты и стоп, и цель, выбираем худший исход.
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

    executed_exit = exit_price * (1 - base.SLIPPAGE)
    ret = ((executed_exit / entry) * (1 - base.FEE) ** 2 - 1) * 100

    return {
        "signal_time": int(df.iloc[signal_i]["time"]),
        "entry_time": int(df.iloc[entry_i]["time"]),
        "exit_time": int(df.iloc[exit_i]["time"]),
        "return_pct": ret,
        "reason": reason,
    }


def run_period(df, signal_indices, start, end, horizon, sl_pct, tp_pct):
    part = df.iloc[start:end].reset_index(drop=True)
    local = [i - start for i in signal_indices if start <= i < end - 1]
    trades = []
    next_entry = 0

    for signal_i in local:
        if signal_i + 1 < next_entry:
            continue
        trade = simulate_trade(part, signal_i, horizon, sl_pct, tp_pct)
        if trade is None:
            continue
        trades.append(trade)
        # Не допускаем перекрывающихся сделок по одной монете.
        next_entry = min(
            len(part),
            (trade["exit_time"] - int(part.iloc[0]["time"])) // base.HOUR_MS + 1
        )

    return trades


def summarize(trades):
    if not trades:
        return {
            "n": 0, "win": 0.0, "avg": 0.0, "avg_win": 0.0,
            "avg_loss": 0.0, "sl": 0, "tp": 0, "time": 0,
        }

    returns = [t["return_pct"] for t in trades]
    wins = [x for x in returns if x > 0]
    losses = [x for x in returns if x <= 0]
    return {
        "n": len(returns),
        "win": len(wins) / len(returns) * 100,
        "avg": sum(returns) / len(returns),
        "avg_win": sum(wins) / len(wins) if wins else 0.0,
        "avg_loss": sum(losses) / len(losses) if losses else 0.0,
        "sl": sum(t["reason"].startswith("SL") for t in trades),
        "tp": sum(t["reason"] == "TP" for t in trades),
        "time": sum(t["reason"] == "TIME" for t in trades),
    }


def combine(per_coin):
    all_trades = []
    for trades in per_coin:
        all_trades.extend(trades)
    return summarize(all_trades)


def main():
    exchange = Exchange()
    print("Тестируем SL/TP. Подбор — только TRAIN_70, проверка — TEST_30.")
    print("Сигнал остаётся базовым; параметры рабочего бота не меняются.")

    coins = exchange.get_top_spot_symbols(
        limit=base.COINS_LIMIT,
        min_turnover=base.MIN_TURNOVER,
        max_spread_percent=base.MAX_SPREAD_PERCENT,
    )
    coins = [c for c in coins if base.is_suitable_symbol(c["symbol"])]
    print(f"Монет для проверки: {len(coins)}")

    # results[(SL, TP, horizon)][period] = список сделок по монетам.
    results = {
        (sl, tp, h): {"TRAIN_70": [], "TEST_30": []}
        for sl, tp in EXIT_VARIANTS
        for h in HORIZONS
    }

    for n, coin in enumerate(coins, 1):
        symbol = coin["symbol"]
        print(f"\n[{n}/{len(coins)}] {symbol}")
        try:
            d1 = base.add_features(
                base.fetch_history(exchange, symbol, "60", base.HOUR_MS)
            )
            split = int(len(d1) * 0.70)
            signals = base.get_signals(d1, False)

            for sl, tp in EXIT_VARIANTS:
                for h in HORIZONS:
                    train = run_period(d1, signals, 0, split, h, sl, tp)
                    test = run_period(d1, signals, split, len(d1), h, sl, tp)
                    results[(sl, tp, h)]["TRAIN_70"].append(train)
                    results[(sl, tp, h)]["TEST_30"].append(test)

            print(f"  Закрытых 1H свечей: {len(d1)}; готово.")
        except Exception as exc:
            print(f"  ОШИБКА: {exc}")
        time.sleep(0.2)

    print("\n" + "=" * 112)
    print("TRAIN_70 — СРАВНЕНИЕ ВАРИАНТОВ")
    train_summary = {}
    for h in HORIZONS:
        print(f"\nГоризонт {h} часов")
        for sl, tp in EXIT_VARIANTS:
            s = combine(results[(sl, tp, h)]["TRAIN_70"])
            train_summary[(sl, tp, h)] = s
            print(
                f"SL={sl:.1f}% TP={tp:.1f}% | сделок={s['n']:>5} "
                f"| win={s['win']:>6.2f}% | средняя={s['avg']:>7.3f}% "
                f"| avg win={s['avg_win']:>6.3f}% | avg loss={s['avg_loss']:>7.3f}% "
                f"| SL={s['sl']} TP={s['tp']} TIME={s['time']}"
            )

    # Лучший средний результат на TRAIN при достаточном количестве сделок.
    chosen = {}
    for h in HORIZONS:
        candidates = []
        for sl, tp in EXIT_VARIANTS:
            s = train_summary[(sl, tp, h)]
            if s["n"] >= MIN_TRAIN_TRADES:
                candidates.append((s["avg"], sl, tp, s["n"]))
        if candidates:
            candidates.sort(reverse=True)
            chosen[h] = candidates[0][1:3]

    print("\n" + "=" * 112)
    print("TEST_30 — НЕЗАВИСИМАЯ ПРОВЕРКА ВЫБРАННЫХ НА TRAIN ПАРАМЕТРОВ")
    for h in HORIZONS:
        if h not in chosen:
            print(f"{h}ч | Нет кандидата с минимум {MIN_TRAIN_TRADES} сделок на TRAIN.")
            continue
        sl, tp = chosen[h]
        s = combine(results[(sl, tp, h)]["TEST_30"])
        print(
            f"{h:>2}ч | SL={sl:.1f}% TP={tp:.1f}% | сделок={s['n']:>5} "
            f"| win={s['win']:>6.2f}% | средняя={s['avg']:>7.3f}% "
            f"| avg win={s['avg_win']:>6.3f}% | avg loss={s['avg_loss']:>7.3f}% "
            f"| SL={s['sl']} TP={s['tp']} TIME={s['time']}"
        )

    print("\nВАЖНО:")
    print("- Победитель выбирается по TRAIN_70; TEST_30 не используется для подбора.")
    print("- Сравнение нескольких вариантов всё равно создаёт риск переобучения.")
    print("- Это независимые сделки по монетам, а не портфель с общим капиталом.")
    print("- Не учитываются глубина стакана, частичное исполнение и задержка реального ордера.")
    print("- Результаты не меняют настройки основного бота и не являются доказательством прибыли.")
    print("- Реальные и виртуальные ордера не выставлялись.")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"\nКРИТИЧЕСКАЯ ОШИБКА: {exc}")
