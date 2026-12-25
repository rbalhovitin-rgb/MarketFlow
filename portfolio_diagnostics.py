"""Общий портфельный тест с единым календарным периодом для всех монет."""

from datetime import datetime, timezone

import time

from exchange import Exchange
from backtest_diagnostics import (
    COINS_LIMIT,
    MIN_TURNOVER,
    MAX_SPREAD_PERCENT,
    HISTORY_MONTHS,
    HOUR_MS,
    FOUR_HOURS_MS,
    HORIZONS,
    add_features,
    fetch_history,
    attach_4h_trend,
    get_signals,
    run_period,
    summarize,
    is_suitable_symbol,
)
from portfolio_backtest import (
    PortfolioBacktest,
    INITIAL_BALANCE,
    POSITION_SIZE,
    MAX_OPEN_POSITIONS,
)


VARIANTS = {
    "1H_ONLY": False,
    "1H_PLUS_4H": True,
}


def common_calendar_bounds(frames, train_fraction=0.70):
    """Возвращает общие start/end и единую календарную границу TRAIN/TEST."""
    if not frames:
        raise ValueError("Нет исторических данных для общей симуляции")

    if not 0 < train_fraction < 1:
        raise ValueError("train_fraction должен быть между 0 и 1")

    starts = []
    ends = []

    for frame in frames:
        if frame is None or frame.empty or "time" not in frame.columns:
            raise ValueError("Обнаружена пустая или некорректная история монеты")
        starts.append(int(frame["time"].min()))
        ends.append(int(frame["time"].max()))

    start_time = max(starts)
    end_time = min(ends)

    if end_time <= start_time:
        raise ValueError("У монет нет общего календарного промежутка")

    raw_split_time = start_time + int((end_time - start_time) * train_fraction)
    split_time = (raw_split_time // HOUR_MS) * HOUR_MS

    if split_time <= start_time or split_time >= end_time:
        raise ValueError("Общий период слишком короткий для разделения 70/30")

    return start_time, split_time, end_time


def convert_trade(symbol, trade):
    """Преобразует сделку диагностики в формат портфельного движка."""
    return {
        "symbol": symbol,
        "entry_time": trade["entry_time"],
        "exit_time": trade["exit_time"],
        "entry_price": trade["entry_price"],
        "mark_prices": trade["mark_prices"],
        "return_percent": trade["return_pct"],
        "reason": trade["reason"],
    }


def monthly_returns(equity_curve, initial_balance):
    """Доходность по месяцам на основе фактической кривой капитала."""
    month_ends = {}

    for point in equity_curve:
        timestamp = point.get("time")
        if timestamp is None:
            continue

        month = datetime.fromtimestamp(
            timestamp / 1000, tz=timezone.utc
        ).strftime("%Y-%m")

        month_ends[month] = float(point["equity"])

    result = []
    previous_equity = None

    for month, equity in sorted(month_ends.items()):
        # Первый месяц может быть неполным: не выдаём его за полный месячный результат.
        change = (
            None if previous_equity is None
            else (equity / previous_equity - 1) * 100
        )
        result.append((month, equity, change))
        previous_equity = equity

    return result


def analyse_aligned_coin(symbol, df1, df4, start_time, split_time, end_time):
    """Анализирует монету на общих календарных границах."""
    merged = attach_4h_trend(df1, df4)

    merged = merged[
        (merged["time"] >= start_time) &
        (merged["time"] <= end_time)
    ].copy().reset_index(drop=True)

    if len(merged) < 200:
        raise ValueError(f"{symbol}: недостаточно свечей в общем периоде")

    split_index = int(
        (merged["time"] < split_time).sum()
    )

    if split_index < 50 or len(merged) - split_index < 50:
        raise ValueError(f"{symbol}: недостаточно свечей в TRAIN или TEST")

    output = {"symbol": symbol, "results": {}}

    for variant, use_4h in VARIANTS.items():
        signals = get_signals(merged, use_4h)

        periods = (
            ("TRAIN_70", 0, split_index),
            ("TEST_30", split_index, len(merged)),
        )

        for period, start, end in periods:
            for horizon in HORIZONS:
                trades, signal_count = run_period(
                    merged, signals, start, end, horizon
                )
                output["results"][(variant, period, horizon)] = (
                    trades, signal_count
                )

    return output


def collect_portfolio_trades(results, variant, period, horizon):
    """Объединяет сделки монет в один временной поток."""
    trades = []

    for item in results:
        raw_trades, _ = item["results"][(variant, period, horizon)]
        for trade in raw_trades:
            trades.append(convert_trade(item["symbol"], trade))

    return trades


def print_scenario(results, variant, period, horizon):
    trades = collect_portfolio_trades(
        results, variant, period, horizon
    )

    engine = PortfolioBacktest(
        initial_balance=INITIAL_BALANCE,
        position_size=POSITION_SIZE,
        max_open_positions=MAX_OPEN_POSITIONS,
    )

    report = engine.run(trades)

    print("\n" + "=" * 76)
    print(f"{variant} | {period} | горизонт {horizon} ч")
    print("=" * 76)
    print(f"Исходных сделок: {len(trades)}")
    print(f"Исполнено сделок: {report['trades']}")
    print(f"Пропущено сделок: {report['skipped_trades']}")
    print(f"Прибыльных: {report['wins']}")
    print(f"Убыточных: {report['losses']}")
    print(f"Win rate: {report['win_rate']:.2f}%")
    print(f"Начальный капитал: {report['initial_balance']:.2f} USDT")
    print(f"Итоговый капитал: {report['final_equity']:.2f} USDT")
    print(f"Доходность: {report['total_return']:.2f}%")
    print(f"Максимальная просадка: {report['max_drawdown']:.2f}%")
    print(f"Свободные средства: {report['cash']:.2f} USDT")
    print(f"Открытых позиций в конце: {report['open_positions']}")

    months = monthly_returns(engine.equity_curve, INITIAL_BALANCE)

    print("\nПомесячная динамика капитала (UTC):")
    if not months:
        print("  Нет данных")
    else:
        for month, equity, change in months:
            if change is None:
                print(f"  {month}: {equity:.2f} USDT (первый, возможно неполный период)")
            else:
                print(
                    f"  {month}: {equity:.2f} USDT "
                    f"({change:+.2f}% за месяц)"
                )

    return report


def main():
    exchange = Exchange()

    print(
        f"Загрузка истории до {HISTORY_MONTHS} месяцев. "
        "Реальные ордера выключены."
    )

    coins = exchange.get_top_spot_symbols(
        limit=COINS_LIMIT,
        min_turnover=MIN_TURNOVER,
        max_spread_percent=MAX_SPREAD_PERCENT,
    )

    coins = [
        coin for coin in coins
        if is_suitable_symbol(coin["symbol"])
    ]

    print(f"Подходящих монет: {len(coins)}")

    histories = {}
    failed = []

    for number, coin in enumerate(coins, 1):
        symbol = coin["symbol"]
        print(f"\n[{number}/{len(coins)}] Загружаю {symbol}")

        try:
            df1 = add_features(
                fetch_history(exchange, symbol, "60", HOUR_MS)
            )
            df4 = add_features(
                fetch_history(exchange, symbol, "240", FOUR_HOURS_MS)
            )

            histories[symbol] = (df1, df4)
            print(f"  Успешно: 1H={len(df1)}, 4H={len(df4)}")

        except Exception as exc:
            failed.append((symbol, str(exc)))
            print(f"  ОШИБКА: {exc}")

        time.sleep(0.2)

    if not histories:
        raise RuntimeError("Не удалось загрузить историю ни одной монеты")

    start_time, split_time, end_time = common_calendar_bounds(
        [pair[0] for pair in histories.values()]
    )

    print("\n" + "=" * 76)
    print("ОБЩИЕ КАЛЕНДАРНЫЕ ГРАНИЦЫ")
    print("=" * 76)
    print(
        "Начало: ",
        datetime.fromtimestamp(start_time / 1000, timezone.utc)
    )
    print(
        "Граница TRAIN/TEST: ",
        datetime.fromtimestamp(split_time / 1000, timezone.utc)
    )
    print(
        "Конец:  ",
        datetime.fromtimestamp(end_time / 1000, timezone.utc)
    )
    print(f"Успешно загружено монет: {len(histories)}")
    print(f"Монет с ошибками: {len(failed)}")

    if failed:
        print("\nМонеты, исключённые из портфеля:")
        for symbol, error in failed:
            print(f"  {symbol}: {error}")

    results = []

    for symbol, (df1, df4) in histories.items():
        try:
            item = analyse_aligned_coin(
                symbol, df1, df4,
                start_time, split_time, end_time
            )
            results.append(item)
        except Exception as exc:
            print(f"Ошибка анализа {symbol}: {exc}")
            failed.append((symbol, str(exc)))

    if not results:
        raise RuntimeError("Не удалось подготовить сделки для портфеля")

    print("\n" + "=" * 76)
    print("ПОРТФЕЛЬНАЯ СИМУЛЯЦИЯ")
    print("=" * 76)
    print(f"Монет в портфеле: {len(results)}")
    print(f"Начальный капитал: {INITIAL_BALANCE:.2f} USDT")
    print(f"Размер позиции: {POSITION_SIZE * 100:.1f}% текущего капитала")
    print(f"Максимум одновременных позиций: {MAX_OPEN_POSITIONS}")
    print("Плечо: нет")
    print("Комиссии и проскальзывание учтены в результатах сделок.")
    print("TRAIN и TEST рассчитываются независимо, с отдельным капиталом.")

    for period in ("TRAIN_70", "TEST_30"):
        for variant in VARIANTS:
            for horizon in HORIZONS:
                print_scenario(
                    results, variant, period, horizon
                )

    print("\n" + "=" * 76)
    print("ПОРТФЕЛЬНАЯ ДИАГНОСТИКА ЗАВЕРШЕНА")
    print("Это историческая симуляция, не прогноз доходности.")
    print("TEST_30 нельзя использовать для подбора параметров.")
    print("Реальные и виртуальные ордера не выставлялись.")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"\nКРИТИЧЕСКАЯ ОШИБКА: {exc}")
        raise
