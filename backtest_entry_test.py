"""
Тест качества BUY-входа для Bybit SPOT.
Использует базовый SL=2%, TP=4% из backtest_diagnostics.py.
Подбирает лучший вариант только на TRAIN_70 и проверяет его на TEST_30.

Не выставляет реальные/виртуальные ордера и не меняет основной бот/кошелёк.

Запуск:
    python -m py_compile backtest_entry_test.py
    python backtest_entry_test.py
"""
import time
import pandas as pd

from exchange import Exchange
import backtest_diagnostics as base


VARIANTS = (
    "BASE_1H",
    "TREND_4H",
    "ADX_20_PLUS",
    "RSI_50_65",
    "NO_CHASE_ATR",
    "PULLBACK_RECLAIM",
    "COMBINED",
)
MIN_TRAIN_TRADES = 100


def make_signal_indices(df):
    # Исходный сигнал 1H из диагностического файла.
    base_mask = (
        (df["EMA20"] > df["EMA50"]) &
        (df["RSI"] > 50) & (df["RSI"] < 70) &
        (df["close"] > df["EMA20"]) &
        df[["ADX14", "ATR_PCT", "VOL_RATIO"]].notna().all(axis=1)
    )

    # Цена не должна быть слишком далеко от EMA20:
    # расстояние от EMA20 не более 1.5 значения ATR.
    distance_in_atr = (df["close"] - df["EMA20"]) / df["ATR14"].replace(0, float("nan"))
    no_chase = distance_in_atr <= 1.5

    # Откат и возврат выше EMA20:
    # предыдущая свеча закрылась на/ниже EMA20, текущая закрылась выше EMA20.
    prev_below = df["close"].shift(1) <= df["EMA20"].shift(1)
    reclaim = prev_below & (df["close"] > df["EMA20"])

    masks = {
        "BASE_1H": base_mask,
        "TREND_4H": base_mask & (df["TREND4H"] == "UP"),
        "ADX_20_PLUS": base_mask & (df["ADX14"] >= 20),
        "RSI_50_65": base_mask & (df["RSI"] >= 50) & (df["RSI"] <= 65),
        "NO_CHASE_ATR": base_mask & no_chase,
        "PULLBACK_RECLAIM": base_mask & reclaim,
        "COMBINED": (
            base_mask &
            (df["TREND4H"] == "UP") &
            (df["ADX14"] >= 20) &
            (df["RSI"] <= 65) &
            no_chase &
            reclaim
        ),
    }
    return {name: list(df.index[mask.fillna(False)]) for name, mask in masks.items()}


def collect_summary(results, variant, period, horizon):
    trades = []
    signals = 0
    for item in results:
        t, n = item[(variant, period, horizon)]
        trades.extend(t)
        signals += n
    return base.summarize(trades), signals


def main():
    exchange = Exchange()
    print("Тестируем условия входа. SL=2%, TP=4% — без изменений.")
    print("Подбор только на TRAIN_70; TEST_30 используется один раз для проверки.")

    coins = exchange.get_top_spot_symbols(
        limit=base.COINS_LIMIT,
        min_turnover=base.MIN_TURNOVER,
        max_spread_percent=base.MAX_SPREAD_PERCENT,
    )
    coins = [c for c in coins if base.is_suitable_symbol(c["symbol"])]
    print(f"Монет для проверки: {len(coins)}")

    all_results = []
    for n, coin in enumerate(coins, 1):
        symbol = coin["symbol"]
        print(f"\n[{n}/{len(coins)}] {symbol}")
        try:
            d1 = base.add_features(
                base.fetch_history(exchange, symbol, "60", base.HOUR_MS)
            )
            d4 = base.add_features(
                base.fetch_history(exchange, symbol, "240", base.FOUR_HOURS_MS)
            )
            df = base.attach_4h_trend(d1, d4)
            split = int(len(df) * 0.70)
            signals_by_variant = make_signal_indices(df)

            item = {}
            for variant, signals in signals_by_variant.items():
                for period, start, end in (
                    ("TRAIN_70", 0, split),
                    ("TEST_30", split, len(df)),
                ):
                    for horizon in base.HORIZONS:
                        trades, signal_count = base.run_period(
                            df, signals, start, end, horizon
                        )
                        item[(variant, period, horizon)] = (trades, signal_count)
            all_results.append(item)
            print(f"  1H свечей: {len(d1)}; 4H свечей: {len(d4)}; готово.")
        except Exception as exc:
            print(f"  ОШИБКА: {exc}")
        time.sleep(0.2)

    if not all_results:
        print("\nНе удалось получить результаты ни по одной монете.")
        return

    print("\n" + "=" * 108)
    print("TRAIN_70 — СРАВНЕНИЕ ВАРИАНТОВ ВХОДА")
    train_scores = {}
    for horizon in base.HORIZONS:
        print(f"\nГоризонт {horizon} часов")
        for variant in VARIANTS:
            s, signals = collect_summary(all_results, variant, "TRAIN_70", horizon)
            train_scores[(variant, horizon)] = s
            print(
                f"{variant:<18} сигналов={signals:>5} сделок={s['n']:>5} "
                f"| win={s['win_rate']:>6.2f}% | средняя={s['avg']:>7.3f}% "
                f"| SL={s['sl']} TP={s['tp']} TIME={s['time']}"
            )

    # Для каждого горизонта выбираем максимум средней доходности на TRAIN.
    # Минимум сделок защищает от выбора варианта с единичными наблюдениями.
    selected = {}
    for horizon in base.HORIZONS:
        candidates = [
            (train_scores[(v, horizon)]["avg"], v)
            for v in VARIANTS
            if train_scores[(v, horizon)]["n"] >= MIN_TRAIN_TRADES
        ]
        if candidates:
            selected[horizon] = max(candidates)[1]

    print("\n" + "=" * 108)
    print("TEST_30 — НЕЗАВИСИМАЯ ПРОВЕРКА ВАРИАНТА, ВЫБРАННОГО НА TRAIN")
    for horizon in base.HORIZONS:
        if horizon not in selected:
            print(f"{horizon}ч | Нет варианта с минимум {MIN_TRAIN_TRADES} сделок на TRAIN.")
            continue
        variant = selected[horizon]
        s, signals = collect_summary(all_results, variant, "TEST_30", horizon)
        print(
            f"{horizon:>2}ч | {variant:<18} сигналов={signals:>5} сделок={s['n']:>5} "
            f"| win={s['win_rate']:>6.2f}% | средняя={s['avg']:>7.3f}% "
            f"| SL={s['sl']} TP={s['tp']} TIME={s['time']}"
        )

    print("\nВАЖНО:")
    print("- Все варианты используют одинаковые SL=2%, TP=4%, комиссию и проскальзывание.")
    print("- Выбор делается только по TRAIN_70; не меняйте параметры по результатам TEST_30.")
    print("- PULLBACK_RECLAIM проверяет возврат закрытия выше EMA20 после закрытия ниже/на EMA20.")
    print("- NO_CHASE_ATR ограничивает расстояние цены от EMA20 значением 1.5 ATR.")
    print("- Это независимые сделки по монетам, а не портфель с общим капиталом.")
    print("- Текущий список монет может создавать survivorship bias.")
    print("- Реальные и виртуальные ордера не выставлялись; основной бот не менялся.")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"\nКРИТИЧЕСКАЯ ОШИБКА: {exc}")
