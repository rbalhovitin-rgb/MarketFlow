"""
Проверка устойчивости текущих BUY-сигналов на нескольких последовательных
временных отрезках. Параметры не подбираются.

Сравниваются:
- BASE_1H: текущий сигнал на 1H;
- TREND_4H: тот же сигнал с подтверждением тренда на 4H;
- ADX_20_PLUS: тот же сигнал с ADX >= 20.

Фиксированные условия выхода берутся из backtest_diagnostics.py:
SL=2%, TP=4%, комиссия 0.10% и проскальзывание 0.05% на сторону.

История каждого инструмента делится так:
первые 50% — начальный участок (не оценивается),
следующие три равных участка — TEST_A, TEST_B, TEST_C.

Не выставляет реальные/виртуальные ордера, не меняет основной бот и базу.
"""
import time

from exchange import Exchange
import backtest_diagnostics as base


VARIANTS = ("BASE_1H", "TREND_4H", "ADX_20_PLUS")
TEST_SEGMENTS = ("TEST_A", "TEST_B", "TEST_C")


def get_variant_signals(df):
    valid = df[["ADX14", "ATR_PCT", "VOL_RATIO"]].notna().all(axis=1)
    common = (
        (df["EMA20"] > df["EMA50"]) &
        (df["RSI"] > 50) &
        (df["RSI"] < 70) &
        (df["close"] > df["EMA20"]) &
        valid
    )
    masks = {
        "BASE_1H": common,
        "TREND_4H": common & (df["TREND4H"] == "UP"),
        "ADX_20_PLUS": common & (df["ADX14"] >= 20),
    }
    return {
        name: list(df.index[mask.fillna(False)])
        for name, mask in masks.items()
    }


def summarize_all(results, variant, segment):
    trades = []
    signals = 0
    for item in results:
        t, n = item[(variant, segment)]
        trades.extend(t)
        signals += n
    return base.summarize(trades), signals


def main():
    exchange = Exchange()
    print("Проверка устойчивости на трёх последовательных периодах.")
    print("Сигналы и SL/TP заранее зафиксированы; подбора параметров нет.")

    coins = exchange.get_top_spot_symbols(
        limit=base.COINS_LIMIT,
        min_turnover=base.MIN_TURNOVER,
        max_spread_percent=base.MAX_SPREAD_PERCENT,
    )
    coins = [c for c in coins if base.is_suitable_symbol(c["symbol"])]
    print(f"Монет для проверки: {len(coins)}")

    results = []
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
            signals = get_variant_signals(df)

            # Первые 50% оставляем для прогрева индикаторов/истории.
            # Последние 50% делим на три последовательных тестовых блока.
            start = int(len(df) * 0.50)
            remaining = len(df) - start
            edges = [
                start,
                start + remaining // 3,
                start + (2 * remaining) // 3,
                len(df),
            ]
            item = {}
            for variant, indices in signals.items():
                for segment, left, right in zip(
                    TEST_SEGMENTS, edges[:-1], edges[1:]
                ):
                    trades, signal_count = base.run_period(
                        df, indices, left, right, 10
                    )
                    item[(variant, segment)] = (trades, signal_count)
            results.append(item)
            print(
                f"  1H свечей: {len(d1)}; 4H свечей: {len(d4)}; "
                f"тестовые блоки: {edges[1]-edges[0]}, "
                f"{edges[2]-edges[1]}, {edges[3]-edges[2]} свечей."
            )
        except Exception as exc:
            print(f"  ОШИБКА: {exc}")
        time.sleep(0.2)

    if not results:
        print("\nНет результатов.")
        return

    print("\n" + "=" * 112)
    print("РЕЗУЛЬТАТЫ ПО КАЖДОМУ ПОСЛЕДОВАТЕЛЬНОМУ ПЕРИОДУ")
    for segment in TEST_SEGMENTS:
        print(f"\n{segment}")
        for variant in VARIANTS:
            s, signals = summarize_all(results, variant, segment)
            print(
                f"{variant:<14} сигналов={signals:>5} сделок={s['n']:>5} "
                f"| win={s['win_rate']:>6.2f}% | средняя={s['avg']:>7.3f}% "
                f"| средняя прибыль={s['avg_win']:>7.3f}% "
                f"| средний убыток={s['avg_loss']:>7.3f}% "
                f"| SL={s['sl']} TP={s['tp']} TIME={s['time']}"
            )

    print("\nВАЖНО:")
    print("- Это последовательная проверка стабильности, а не поиск лучшего фильтра.")
    print("- Все три варианта используют один SL=2%, TP=4% и горизонт 10 часов.")
    print("- Результаты объединяют независимые сделки по монетам, это не общий портфель.")
    print("- Состав монет выбран по текущей ликвидности; возможен survivorship bias.")
    print("- Тест не учитывает глубину стакана, частичное исполнение и задержки.")
    print("- Никакие реальные/виртуальные ордера не выставлялись.")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"\nКРИТИЧЕСКАЯ ОШИБКА: {exc}")
