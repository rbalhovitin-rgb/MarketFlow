
import time

from exchange import Exchange
from indicators import add_ema, add_rsi
from strategy import analyze_market, get_signal


# Настройки сканера
COINS_LIMIT = 20
MIN_TURNOVER = 5_000_000
MAX_SPREAD_PERCENT = 0.3

# Таймфреймы
ENTRY_INTERVAL = "60"       # 1 час — поиск точки входа
TREND_INTERVAL = "240"      # 4 часа — проверка основного тренда

CANDLE_LIMIT = 200

INTERVAL_DURATION_MS = {
    "60": 60 * 60 * 1000,
    "240": 4 * 60 * 60 * 1000
}


def get_closed_candles(df, interval):
    """Оставляет только полностью закрытые свечи."""

    if df is None or len(df) == 0:
        return df

    duration = INTERVAL_DURATION_MS[interval]
    current_time_ms = int(time.time() * 1000)
    last_candle_start = int(df.iloc[-1]["time"])

    if last_candle_start + duration > current_time_ms:
        return df.iloc[:-1].copy()

    return df.copy()


def prepare_candles(exchange, symbol, interval):
    """Получает свечи и рассчитывает EMA и RSI."""

    df = exchange.get_candles(
        symbol=symbol,
        interval=interval,
        limit=CANDLE_LIMIT
    )

    if df is None or len(df) < 60:
        raise ValueError(
            f"{interval}: недостаточно свечей для анализа"
        )

    df = add_ema(df)
    df = add_rsi(df)

    closed_df = get_closed_candles(df, interval)

    if closed_df is None or len(closed_df) < 50:
        raise ValueError(
            f"{interval}: недостаточно закрытых свечей"
        )

    return closed_df


def determine_trend(last):
    """Определяет направление тренда по EMA20 и EMA50."""

    ema20 = float(last["EMA20"])
    ema50 = float(last["EMA50"])

    if ema20 > ema50:
        return "UP"

    if ema20 < ema50:
        return "DOWN"

    return "SIDEWAYS"


def scan_one_coin(exchange, coin):
    """
    Анализирует одну монету на 1H и 4H.
    Не совершает покупок и продаж.
    """

    symbol = coin["symbol"]

    try:
        # Получаем часовые свечи
        df_1h = prepare_candles(
            exchange,
            symbol,
            ENTRY_INTERVAL
        )

        last_1h = df_1h.iloc[-1]

        # Основной сигнал по существующей стратегии
        score, reasons = analyze_market(df_1h)
        signal = get_signal(df_1h)

        trend_1h = determine_trend(last_1h)

        # Получаем четырёхчасовые свечи
        df_4h = prepare_candles(
            exchange,
            symbol,
            TREND_INTERVAL
        )

        last_4h = df_4h.iloc[-1]
        trend_4h = determine_trend(last_4h)

        # Проверяем, подтверждает ли 4H покупку
        if signal == "BUY" and trend_4h == "UP":
            decision = "BUY_CONFIRMED"
            decision_text = "Покупка подтверждена двумя таймфреймами"

        elif signal == "BUY":
            decision = "BUY_BLOCKED"
            decision_text = "BUY заблокирован: тренд 4H не восходящий"

        else:
            decision = "NO_BUY"
            decision_text = "Условий для покупки пока нет"

        return {
            "symbol": symbol,
            "signal": str(signal),
            "trend_1h": trend_1h,
            "trend_4h": trend_4h,
            "decision": decision,
            "decision_text": decision_text,
            "score": float(score),
            "price": float(last_1h["close"]),
            "rsi": float(last_1h["RSI"]),
            "ema20": float(last_1h["EMA20"]),
            "ema50": float(last_1h["EMA50"]),
            "turnover24h": float(coin["turnover24h"]),
            "spread_percent": float(coin["spread_percent"]),
            "reasons": reasons,
            "status": "OK"
        }

    except Exception as error:
        return {
            "symbol": symbol,
            "signal": "ERROR",
            "trend_1h": "-",
            "trend_4h": "-",
            "decision": "ERROR",
            "decision_text": "Не удалось проверить монету",
            "score": 0,
            "price": 0,
            "rsi": 0,
            "ema20": 0,
            "ema50": 0,
            "turnover24h": float(coin.get("turnover24h", 0)),
            "spread_percent": float(coin.get("spread_percent", 0)),
            "reasons": str(error),
            "status": "ERROR"
        }


def scan_market(limit=COINS_LIMIT):
    """Находит ликвидные монеты и анализирует их на 1H и 4H."""

    exchange = Exchange()

    print("\nПолучаем список подходящих монет с Bybit...")

    coins = exchange.get_top_spot_symbols(
        limit=limit,
        min_turnover=MIN_TURNOVER,
        max_spread_percent=MAX_SPREAD_PERCENT
    )

    if not coins:
        print("Подходящие монеты не найдены.")
        return []

    print(f"Найдено монет: {len(coins)}")
    print("Таймфреймы анализа: 1H и 4H")
    print("\nНачинаем анализ...\n")

    results = []

    for number, coin in enumerate(coins, start=1):
        print(
            f"[{number}/{len(coins)}] "
            f"Проверяем {coin['symbol']}..."
        )

        result = scan_one_coin(exchange, coin)
        results.append(result)

        if result["status"] == "OK":
            print(
                f"  1H: {result['signal']} | "
                f"Тренд 1H: {result['trend_1h']} | "
                f"Тренд 4H: {result['trend_4h']}"
            )
            print(f"  Решение: {result['decision_text']}")
        else:
            print(f"  Ошибка: {result['reasons']}")

    # Сначала подтверждённые BUY, затем заблокированные BUY,
    # затем остальные сигналы, в конце ошибки.
    decision_order = {
        "BUY_CONFIRMED": 0,
        "BUY_BLOCKED": 1,
        "NO_BUY": 2,
        "ERROR": 3
    }

    results.sort(
        key=lambda item: (
            decision_order.get(item["decision"], 4),
            -item["score"]
        )
    )

    return results


def print_scan_results(results):
    """Печатает итоговый рейтинг монет."""

    print("\n" + "=" * 80)
    print("ИТОГИ СКАНИРОВАНИЯ РЫНКА")
    print("=" * 80)

    if not results:
        print("Нет результатов для отображения.")
        return

    confirmed_count = 0

    for number, item in enumerate(results, start=1):

        if item["status"] != "OK":
            print(
                f"{number}. {item['symbol']} | "
                f"ОШИБКА: {item['reasons']}"
            )
            continue

        if item["decision"] == "BUY_CONFIRMED":
            confirmed_count += 1

        print(
            f"{number}. {item['symbol']} | "
            f"Сигнал 1H: {item['signal']} | "
            f"Тренд 1H: {item['trend_1h']} | "
            f"Тренд 4H: {item['trend_4h']}"
        )

        print(f"   Решение: {item['decision_text']}")

        print(
            f"   Цена: {item['price']} | "
            f"RSI: {item['rsi']:.2f} | "
            f"EMA20: {item['ema20']:.6f} | "
            f"EMA50: {item['ema50']:.6f}"
        )

        print(
            f"   Оборот: {item['turnover24h']:,.0f} USDT | "
            f"Спред: {item['spread_percent']:.3f}%"
        )

        print(f"   Причины 1H: {item['reasons']}")
        print("-" * 80)

    print(
        f"\nКандидатов с подтверждением BUY на 1H и 4H: "
        f"{confirmed_count}"
    )


if __name__ == "__main__":
    try:
        scan_results = scan_market(limit=COINS_LIMIT)
        print_scan_results(scan_results)

        print("\nСканирование завершено.")
        print("Реальные и виртуальные сделки не совершались.")

    except Exception as error:
        print(f"\nОшибка сканера: {error}")
        print("Проверь подключение к интернету и настройки проекта.")
