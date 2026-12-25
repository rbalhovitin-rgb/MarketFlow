import asyncio
import time
from logging_config import setup_logging
from datetime import datetime, timezone




from exchange import Exchange
from candle_utils import get_closed_candles
from indicators import add_ema, add_rsi, get_trend
from strategy import get_signal, analyze_market
from risk_manager import calculate_levels

from trade_history import (
    init_db as init_signal_db,
    record_signal,
    update_open_signals,
)
from spot_portfolio import (
    init_portfolio,
    get_wallet,
    buy_spot,
    check_position_exit,
    check_position_exit_price,
    get_trade_history,
)

from market_stream import MarketStream

from spot_portfolio import (
    init_portfolio,
    get_wallet,
    buy_spot,
    check_position_exit,
    get_trade_history,
)

from telegram_bot import (
    send_message,
    start_telegram_bot,
    stop_telegram_bot,
    set_last_analysis,
    get_control_state,
    consume_analysis_request,
)

logger = setup_logging()

# ============================================================
# НАСТРОЙКИ БОТА
# ============================================================

SYMBOL = "BTCUSDT"
SCAN_INTERVAL = 300             # анализ и сообщение каждые 5 минут
TRADE_CHECK_INTERVAL = 60       # проверка SL/TP каждую минуту
TELEGRAM_RECONNECT_INTERVAL = 60  # Повторное подключение Telegram раз в минуту
ANALYSIS_INTERVAL = "60"        # сигнал рассчитываем по часовым свечам
TRADE_INTERVAL = "5"            # SL/TP проверяем по 5-минутным свечам
CANDLE_LIMIT = 1000

INITIAL_BALANCE = 1000.0        # стартовый виртуальный баланс
BUY_BUDGET = 100.0              # сумма одной виртуальной покупки
FEE_RATE = 0.001                # временная комиссия 0.1% за сторону

exchange = Exchange()


# ============================================================
# ВСПОМОГАТЕЛЬНЫЕ ФУНКЦИИ
# ============================================================

def to_utc_datetime(value):
    """Преобразует время свечи Bybit (миллисекунды) в дату UTC."""
    if isinstance(value, (int, float)) or str(value).strip().isdigit():
        return datetime.fromtimestamp(float(value) / 1000, tz=timezone.utc)
    parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def latest_trade_created_at():
    """Возвращает время последней покупки из журнала портфеля."""
    history = get_trade_history(limit=1)
    if not history:
        return None
    value = history[0].get("created_at")
    if not value:
        return None
    return to_utc_datetime(value)


def portfolio_summary():
    wallet = get_wallet()
    return (
        "\n\n💼 ВИРТУАЛЬНЫЙ ПОРТФЕЛЬ\n"
        f"Свободно: {wallet['usdt_balance']:.2f} USDT\n"
        f"Открытых позиций: {wallet['open_positions']}\n"
        f"BTC в портфеле: {wallet['btc_quantity']:.8f}"
    )


# ============================================================
# ПРОВЕРКА ОТКРЫТОЙ ПОЗИЦИИ ПО ЗАКРЫТЫМ 5-МИНУТНЫМ СВЕЧАМ
# ============================================================

async def check_spot_position(candles=None):
    """Проверяет открытую позицию по закрытым 5-минутным свечам."""

    wallet = await asyncio.to_thread(get_wallet)
    if wallet["open_positions"] == 0:
        return None

    history = await asyncio.to_thread(get_trade_history, 1)
    if not history:
        return None

    open_trade = next(
        (trade for trade in history if trade["status"] == "OPEN"),
        None,
    )
    if open_trade is None:
        return None

    entry_time = to_utc_datetime(open_trade["created_at"])

    if candles is None:
        candles = await asyncio.to_thread(
            exchange.get_candles,
            SYMBOL,
            TRADE_INTERVAL,
            CANDLE_LIMIT,
        )

    if candles is None or candles.empty:
        return None

    closed_candles = get_closed_candles(
        candles,
        TRADE_INTERVAL,
    )

    closed_candles["_utc_time"] = (
        closed_candles["time"].apply(to_utc_datetime)
    )

    eligible = closed_candles[
        closed_candles["_utc_time"] >= entry_time
    ]

    for _, candle in eligible.iterrows():
        result = await asyncio.to_thread(
            check_position_exit,
            float(candle["high"]),
            float(candle["low"]),
            fee_rate=FEE_RATE,
            open_price=float(candle["open"]),
        )

        if result and result.get("status") == "SOLD":
            return result

    return None


async def check_spot_position_live(market_stream, next_http_check):
    """Контролирует открытую позицию по WebSocket с HTTP-резервом."""

    wallet = await asyncio.to_thread(get_wallet)

    if wallet["open_positions"] == 0:
        return None, next_http_check

    # Сначала используем только свежую цену WebSocket.
    price = market_stream.get_latest_price()
    price_source = "WebSocket"

    # Если WebSocket не предоставляет свежую цену,
    # используем HTTP не чаще одного раза в 5 секунд.
    current_time = time.monotonic()

    if price is None and current_time >= next_http_check:
        next_http_check = current_time + 5.0

        try:
            price = await asyncio.to_thread(
                exchange.get_price,
                SYMBOL,
            )
            price_source = "HTTP"
        except Exception:
            logger.warning(
                "Не удалось получить резервную цену через HTTP.",
                exc_info=True,
            )

    if price is None:
        return None, next_http_check

    try:
        result = await asyncio.to_thread(
            check_position_exit_price,
            price,
            fee_rate=FEE_RATE,
        )

        if result and result.get("status") == "SOLD":
            logger.info(
                "Позиция закрыта по %s. Цена: %.8f",
                price_source,
                price,
            )
            return result, next_http_check

    except Exception:
        logger.exception(
            "Ошибка контроля позиции по текущей цене."
        )

    return None, next_http_check


async def check_signal_history(candles=None):
    """Проверяет сохранённые сигналы по закрытым 5-минутным свечам."""

    if candles is None:
        candles = await asyncio.to_thread(
            exchange.get_candles,
            SYMBOL,
            TRADE_INTERVAL,
            CANDLE_LIMIT,
        )

    if candles is None or candles.empty:
        return []

    closed_candles = get_closed_candles(
        candles,
        TRADE_INTERVAL,
    )

    closed_signals = await asyncio.to_thread(
        update_open_signals,
        SYMBOL,
        closed_candles,
    )

    return closed_signals

async def safe_send_message(message):
    """Отправляет сообщение, не останавливая работу MarketFlow при сбое Telegram."""

    try:
        await send_message(message)
        return True

    except Exception:
        logger.exception(
            "Не удалось отправить сообщение в Telegram. "
            "Основная работа MarketFlow продолжается."
        )
        return False

async def start_telegram_safely():
    """Запускает Telegram, не останавливая MarketFlow при ошибке."""

    try:
        application = await start_telegram_bot()

        logger.info("Telegram успешно подключён к MarketFlow.")

        print("Telegram подключён!")
        return application

    except Exception:
        logger.exception(
            "Не удалось подключить Telegram. "
            "MarketFlow продолжит работу без Telegram."
        )
        return None

async def reconnect_telegram_if_due(
    telegram_app,
    current_time,
    next_retry,
):
    """Повторно подключает Telegram, если наступило время новой попытки."""

    if telegram_app is not None or current_time < next_retry:
        return telegram_app, next_retry

    logger.info("Попытка восстановления соединения Telegram.")

    telegram_app = await start_telegram_safely()

    if telegram_app is not None:
        logger.info("Соединение Telegram успешно восстановлено.")

    next_retry = time.monotonic() + TELEGRAM_RECONNECT_INTERVAL

    return telegram_app, next_retry

async def notify_closed_position(trade):
    reason_text = {
        "STOP_LOSS": "🔴 STOP LOSS",
        "TAKE_PROFIT": "🟢 TAKE PROFIT",
        "MANUAL": "Ручное закрытие",
    }.get(trade.get("reason"), str(trade.get("reason", "Закрыта")))

    message = (
        "📕 ВИРТУАЛЬНАЯ SPOT-ПОЗИЦИЯ ЗАКРЫТА\n\n"
        f"Монета: {trade['symbol']}\n"
        f"Причина: {reason_text}\n"
        f"Цена входа: {trade['entry_price']:.2f} USDT\n"
        f"Цена выхода: {trade['exit_price']:.2f} USDT\n"
        f"Комиссия продажи: {trade['sell_fee']:.4f} USDT\n"
        f"Результат с учётом комиссий: {trade['pnl']:+.4f} USDT\n"
        f"ID сделки: {trade['trade_id']}"
        + portfolio_summary()
    )
    logger.info(
        "Виртуальная позиция закрыта | "
        "ID: %s | Монета: %s | Причина: %s | "
        "Вход: %.8f | Выход: %.8f | PnL: %+.4f USDT",
        trade.get("trade_id"),
        trade.get("symbol"),
        trade.get("reason"),
        trade.get("entry_price", 0),
        trade.get("exit_price", 0),
        trade.get("pnl", 0),
    )

    await safe_send_message(message)
    print(message)


# ============================================================
# АНАЛИЗ РЫНКА И ВИРТУАЛЬНАЯ ПОКУПКА
# ============================================================

async def analyze():
    df = await asyncio.to_thread(
        exchange.get_candles,
        SYMBOL,
        ANALYSIS_INTERVAL,
        200,
    )
    if df is None or df.empty:
        raise ValueError("Bybit не вернул часовые свечи.")

    # Оставляем только полностью закрытые и актуальные часовые свечи.
    df = get_closed_candles(
        df,
        ANALYSIS_INTERVAL,
    )

    df = add_ema(df)
    df = add_rsi(df)

    last = df.iloc[-1]
    score, reasons = analyze_market(df)
    signal = get_signal(df)
    trend = get_trend(df)
    price = float(last["close"])

    # На SPOT покупаем только по BUY. SELL — информационный сигнал,
    # короткие позиции не открываем и автоматически по SELL не продаём.
    levels = calculate_levels(price, "BUY") if signal == "BUY" else None
    buy_result = None

    if signal == "BUY":
        signal_candle_time = to_utc_datetime(last["time"])
        last_created = await asyncio.to_thread(latest_trade_created_at)

        # Не покупаем повторно по одному и тому же закрытому часовому сигналу,
        # даже если программа перезапустилась после закрытия предыдущей сделки.
        already_traded_this_signal = (
            last_created is not None and last_created >= signal_candle_time
        )

        if already_traded_this_signal:
            buy_result = {
                "status": "SKIPPED",
                "reason": "Покупка по этому часовому сигналу уже выполнялась.",
            }
        else:
            buy_result = await asyncio.to_thread(
                buy_spot,
                SYMBOL,
                price,
                BUY_BUDGET,
                levels["sl"],
                levels["tp"],
                fee_rate=FEE_RATE,
            )

        # Записываем только успешно выполненную виртуальную покупку.
    if buy_result and buy_result.get("status") == "BOUGHT":
        try:
            await asyncio.to_thread(
                record_signal,
                SYMBOL,
                "BUY",
                levels["entry"],
                levels["sl"],
                levels["tp"],
                levels["rr"],
            )
        except Exception:
            logger.exception(
                "Виртуальная покупка выполнена, "
                "но не удалось записать сигнал в историю. "
                "ID сделки: %s",
                buy_result.get("trade_id"),
            )

        logger.info(
            "Виртуальная покупка выполнена | "
            "ID: %s | Монета: %s | Цена: %.8f | "
            "Количество BTC: %.8f | Комиссия: %.4f USDT | "
            "Stop Loss: %.8f | Take Profit: %.8f",
            buy_result.get("trade_id"),
            SYMBOL,
            price,
            buy_result.get("btc_quantity", 0),
            buy_result.get("buy_fee", 0),
            levels["sl"],
            levels["tp"],
        )

    wallet = await asyncio.to_thread(get_wallet)

    result = {
        # Эти поля используются Telegram-кнопкой «Уровни сделки».
        "symbol": SYMBOL,
        "price": price,
        "ema20": float(last["EMA20"]),
        "ema50": float(last["EMA50"]),
        "rsi": float(last["RSI"]),
        "score": int(score),
        "signal": signal,
        "trend": trend,
        "reasons": reasons,
        "levels": levels,
        "trade_id": buy_result.get("trade_id") if buy_result else None,
        "closed_signals": [],
        "buy_result": buy_result,
        "wallet": wallet,
        "signal_candle_time": int(last["time"]),
    }

    set_last_analysis(result)

    logger.info(
        "Анализ рынка | Монета: %s | Цена: %.8f | "
        "Сигнал: %s | Оценка: %s/100 | Тренд: %s | "
        "EMA20: %.8f | EMA50: %.8f | RSI: %.2f",
        SYMBOL,
        price,
        signal,
        score,
        trend,
        result["ema20"],
        result["ema50"],
        result["rsi"],
    )

    return result


# ============================================================
# ТЕКСТ АНАЛИЗА ДЛЯ TELEGRAM
# ============================================================


def create_message(data):
    message = (
        f"📊 АНАЛИЗ {data['symbol']} (SPOT)\n\n"
        f"💰 Цена закрытия часа: {data['price']:.2f} USDT\n"
        f"EMA20: {data['ema20']:.2f}\n"
        f"EMA50: {data['ema50']:.2f}\n"
        f"RSI: {data['rsi']:.2f}\n\n"
        f"📈 Тренд: {data['trend']}\n"
        f"🎯 Сигнал: {data['signal']}\n"
        f"⭐ Оценка факторов BUY: {data['score']}/100\n"
        "ℹ️ Это оценка подтверждений условий покупки, а не вероятность прибыли.\n"
    )

    explanations = {
        "BUY": (
            "🟢 Условия BUY выполнены. "
            "Бот может открыть виртуальную покупку, если позиция ещё не открыта "
            "и на балансе достаточно средств."
        ),
        "SELL": (
            "⚠️ Условия SELL выполнены. "
            "Это предупреждение: бот не открывает короткие позиции "
            "и не продаёт BTC только из-за этого сигнала."
        ),
        "WAIT": (
            "⏸ Условия BUY и SELL одновременно не выполнены. "
            "Бот ожидает более ясного сигнала."
        ),
    }

    message += "\n\n" + explanations.get(
        data["signal"],
        "Сигнал требует дополнительной проверки."
    ) + "\n"

    levels = data.get("levels")

    if data["signal"] == "BUY" and levels:
        message += (
            "\n🎯 УРОВНИ ВИРТУАЛЬНОЙ ПОКУПКИ\n"
            f"Вход: {levels['entry']:.2f} USDT\n"
            f"Stop Loss: {levels['sl']:.2f} USDT\n"
            f"Take Profit: {levels['tp']:.2f} USDT\n"
            f"Risk/Reward: {levels['rr']:.2f}\n"
            f"Сумма покупки: {BUY_BUDGET:.2f} USDT\n"
        )

    buy_result = data.get("buy_result")

    if buy_result:
        if buy_result.get("status") == "BOUGHT":
            message += (
                "\n🟢 ВИРТУАЛЬНАЯ ПОКУПКА ВЫПОЛНЕНА\n"
                f"Количество BTC: {buy_result['btc_quantity']:.8f}\n"
                f"Комиссия покупки: {buy_result['buy_fee']:.4f} USDT\n"
                f"ID сделки: {buy_result['trade_id']}\n"
            )

        elif buy_result.get("status") == "SKIPPED":
            message += (
                "\n⏸ Покупка не выполнена: "
                f"{buy_result.get('reason', 'причина не указана')}\n"
            )

    message += "\n📋 ПРИЧИНЫ АНАЛИЗА:\n"

    reasons = data.get("reasons") or [
        "Причины анализа не получены. Проверьте расчёт индикаторов."
    ]

    message += "\n".join(str(reason) for reason in reasons)

    message += portfolio_summary()

    message += (
        "\n\nℹ️ Это виртуальная торговля: "
        "реальные ордера на Bybit не отправляются."
    )

    return message



# ============================================================
# ВЫВОД В КОНСОЛЬ
# ============================================================

def print_analysis(data):
    print("\n" + "=" * 58)
    print("АНАЛИЗ", data["symbol"], "SPOT")
    print("=" * 58)
    print(f"Цена закрытия часа: {data['price']:.2f} USDT")
    print(f"EMA20: {data['ema20']:.2f}")
    print(f"EMA50: {data['ema50']:.2f}")
    print(f"RSI: {data['rsi']:.2f}")
    print("Тренд:", data["trend"])
    print(f"Оценка рынка: {data['score']}/100")
    print("Сигнал:", data["signal"])

    if data.get("buy_result"):
        print("Результат покупки:", data["buy_result"])

    print("Портфель:", data["wallet"])
    print("Причины анализа:")
    for reason in data["reasons"]:
        print("-", reason)
    print("=" * 58)


def print_portfolio_statistics():
    wallet = get_wallet()
    history = get_trade_history(limit=10000)
    closed = [trade for trade in history if trade["status"] == "CLOSED"]
    wins = sum(1 for trade in closed if (trade["pnl"] or 0) > 0)
    losses = sum(1 for trade in closed if (trade["pnl"] or 0) <= 0)
    total_pnl = sum(float(trade["pnl"] or 0) for trade in closed)

    print("\nСТАТИСТИКА ВИРТУАЛЬНОГО SPOT-ПОРТФЕЛЯ")
    print("Свободный баланс:", round(wallet["usdt_balance"], 4), "USDT")
    print("Открытых позиций:", wallet["open_positions"])
    print("BTC в портфеле:", round(wallet["btc_quantity"], 8))
    print("Закрытых сделок:", len(closed))
    print("Прибыльных / убыточных:", wins, "/", losses)
    print("Суммарный результат:", round(total_pnl, 4), "USDT")


# ============================================================
# ОСНОВНОЙ ЦИКЛ
# ============================================================

async def main():
    init_signal_db()  # сохраняем старую базу сигналов, не удаляем её
    await asyncio.to_thread(init_portfolio, INITIAL_BALANCE)
    market_stream = MarketStream(
        symbol=SYMBOL,
        testnet=False,
        stale_after=5.0,
        reconnect_delay=5.0,
        startup_timeout=15.0,
    )
    market_stream.start()
    next_http_price_check = 0.0

    logger.info(
        "MarketFlow запускается | Монета: %s | "
        "Режим: виртуальная SPOT-торговля | "
        "Реальные ордера отключены | "
        "Начальный баланс: %.2f USDT",
        SYMBOL,
        INITIAL_BALANCE,
    )

    logger.info(
        "Настройки | Анализ: %s мин | Контроль позиции: %s мин | "
        "Сканирование: %s сек | Бюджет покупки: %.2f USDT",
        int(ANALYSIS_INTERVAL),
        int(TRADE_INTERVAL),
        SCAN_INTERVAL,
        BUY_BUDGET,
    )

    print("Виртуальный SPOT-портфель подключён.")
    print("Начальные настройки:", get_wallet())
    print("Реальные ордера отключены.")

    last_sent_signal = None
    next_scan = 0.0
    next_trade_check = 0.0
    next_telegram_retry = 0.0
    telegram_app = None

    print("\n" + "=" * 58)
    print("ЗАПУСК TRADING BOT — SPOT / ВИРТУАЛЬНАЯ ТОРГОВЛЯ")
    print("Монета:", SYMBOL)
    print("Анализ: закрытые часовые свечи")
    print("Контроль SL/TP: закрытые 5-минутные свечи")
    print("Сканирование: каждые 5 минут")
    print("=" * 58)

    try:
        telegram_app = await start_telegram_safely()
        next_telegram_retry = (
            time.monotonic() + TELEGRAM_RECONNECT_INTERVAL
        )

        while True:
            monitoring_enabled, _ = get_control_state()
            manual_request = consume_analysis_request()
            current_time = time.monotonic()
                        # Контроль открытой позиции по актуальной цене.
            try:
                closed_trade, next_http_price_check = (
                    await check_spot_position_live(
                        market_stream,
                        next_http_price_check,
                    )
                )

                if closed_trade:
                    await notify_closed_position(closed_trade)
                    print_portfolio_statistics()

            except Exception:
                logger.exception(
                    "Ошибка контроля позиции через MarketStream."
                )
            telegram_app, next_telegram_retry = (
                await reconnect_telegram_if_due(
                    telegram_app,
                    current_time,
                    next_telegram_retry,
                )
            )
            # Проверка истории торговых сигналов.
            # Работает независимо от состояния виртуального портфеля.
            if current_time >= next_trade_check:

                trade_candles = None

                # Один запрос к Bybit для обеих проверок.
                try:
                    trade_candles = await asyncio.to_thread(
                        exchange.get_candles,
                        SYMBOL,
                        TRADE_INTERVAL,
                        CANDLE_LIMIT,
                    )

                    if trade_candles is None or trade_candles.empty:
                        trade_candles = None
                        logger.warning(
                            "Bybit не вернул 5-минутные свечи."
                        )

                except Exception:
                    logger.exception(
                        "Ошибка получения 5-минутных свечей"
                    )

                # Проверка истории торговых сигналов.
                if trade_candles is not None:
                    try:
                        closed_signals = await check_signal_history(
                            trade_candles
                        )

                        for item in closed_signals:
                            result_text = (
                                "🟢 TAKE PROFIT"
                                if item["result"] == "TP"
                                else "🔴 STOP LOSS"
                            )

                            message = (
                                "📊 ИСТОРИЯ ТОРГОВЫХ СИГНАЛОВ\n\n"
                                f"Монета: {SYMBOL}\n"
                                f"Сигнал: {item['signal']}\n"
                                f"Результат: {result_text}\n"
                            f"ID сигнала: {item['id']}\n"
                                f"Время закрытия: {item['closed_at']}"
                        )

                            await safe_send_message(message)
                            print(message)

                    except Exception:
                        logger.exception(
                            "Ошибка проверки истории сигналов"
                        )

                    # Независимая проверка виртуальной SPOT-позиции.
                    try:
                        closed_trade = await check_spot_position(
                            trade_candles
                        )

                        if closed_trade:
                            await notify_closed_position(closed_trade)
                            print_portfolio_statistics()

                    except Exception:
                        logger.exception(
                            "Ошибка проверки виртуальной позиции"
                        )

                next_trade_check = time.monotonic() + TRADE_CHECK_INTERVAL


            should_scan = manual_request or (
                monitoring_enabled and current_time >= next_scan
            )

            if not should_scan:
                await asyncio.sleep(1)
                continue

            try:
                print("\nПолучение рыночных данных...")
                data = await analyze()
                print_analysis(data)
                print_portfolio_statistics()
                next_scan = time.monotonic() + SCAN_INTERVAL
                signal = data["signal"]

                if manual_request:
                    await safe_send_message(create_message(data))
                    print("Ручной анализ обработан.")
                elif monitoring_enabled:
                    if signal in ("BUY", "SELL") and signal != last_sent_signal:
                        message = (
                            "🚨 НОВЫЙ ТОРГОВЫЙ СИГНАЛ (ВИРТУАЛЬНО)\n\n"
                            + create_message(data)
                        )
                        last_sent_signal = signal
                    else:
                        message = "📊 ПЛАНОВЫЙ АНАЛИЗ\n\n" + create_message(data)
                        if signal == "WAIT":
                            last_sent_signal = None

                    await safe_send_message(message)
                    print("Плановый анализ отправлен в Telegram.")

                print("Следующий анализ через 5 минут.")

            except Exception:
                logger.exception("Ошибка анализа рынка")
                print("Бот продолжит работу.")
                next_scan = time.monotonic() + SCAN_INTERVAL

            await asyncio.sleep(1)

    finally:
        logger.info("Начинается штатная остановка MarketFlow.")

        try:
            if telegram_app is not None:
                await stop_telegram_bot(telegram_app)
                print("Telegram отключён.")

        finally:
            stopped = await asyncio.to_thread(market_stream.stop)

            if stopped:
                print("MarketStream остановлен.")
            else:
                logger.error(
                    "Не удалось полностью остановить MarketStream."
                )

            logger.info("Работа MarketFlow завершена.")

if __name__ == "__main__":
    try:
        asyncio.run(
            main(),
            loop_factory=asyncio.SelectorEventLoop,
        )
    except KeyboardInterrupt:
        print("\nБот остановлен пользователем.")
