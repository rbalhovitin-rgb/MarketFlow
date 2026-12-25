
import os
import asyncio
import logging

from datetime import datetime

from dotenv import load_dotenv
from telegram import (
    Bot,
    Update,
    InlineKeyboardButton,
    InlineKeyboardMarkup
)
from telegram.error import BadRequest, RetryAfter, NetworkError
from telegram.ext import (
    Application,
    CommandHandler,
    CallbackQueryHandler,
    ContextTypes
)

from trade_history import get_stats, get_recent


logger = logging.getLogger("marketflow")


load_dotenv()

BOT_TOKEN = os.getenv("BOT_TOKEN")
CHAT_ID = os.getenv("CHAT_ID")

if not BOT_TOKEN:
    raise ValueError("BOT_TOKEN отсутствует в .env")

if not CHAT_ID:
    raise ValueError("CHAT_ID отсутствует в .env")

CHAT_ID = int(CHAT_ID)


# ==========================================
# СОСТОЯНИЕ БОТА
# ==========================================

monitoring_enabled = True
analysis_requested = False
last_analysis = None


# ==========================================
# КЛАВИАТУРА
# ==========================================

def get_keyboard():

    keyboard = [
        [
            InlineKeyboardButton(
                "📊 Получить анализ рынка",
                callback_data="analyze"
            )
        ],
        [
            InlineKeyboardButton(
                "🟢 Запустить мониторинг",
                callback_data="start"
            ),
            InlineKeyboardButton(
                "🔴 Остановить",
                callback_data="stop"
            )
        ],
        [
            InlineKeyboardButton(
                "🎯 Уровни сделки",
                callback_data="levels"
            )
        ],
        [
            InlineKeyboardButton(
                "📈 Статистика торговли",
                callback_data="stats"
            )
        ],
        [
            InlineKeyboardButton(
                "📋 История сделок",
                callback_data="history"
            )
        ]
    ]

    return InlineKeyboardMarkup(keyboard)


# ==========================================
# ОТПРАВКА СООБЩЕНИЙ
# ==========================================

async def send_message(text):
    """Отправляет сообщение в Telegram с повторными попытками."""

    max_attempts = 3

    for attempt in range(1, max_attempts + 1):
        try:
            async with Bot(token=BOT_TOKEN) as bot:
                await bot.send_message(
                    chat_id=CHAT_ID,
                    text=text
                )

            return True

        except RetryAfter as error:
            if attempt == max_attempts:
                logger.exception(
                    "Telegram ограничил частоту отправки. "
                    "Попытки исчерпаны."
                )
                raise

            delay = error.retry_after

            if hasattr(delay, "total_seconds"):
                delay = delay.total_seconds()

            delay = float(delay)

            logger.warning(
                "Telegram ограничил отправку. "
                "Повтор через %.1f секунд. Попытка %s/%s.",
                delay,
                attempt,
                max_attempts,
            )

            await asyncio.sleep(delay)

        except BadRequest:
            logger.error(
                "Telegram отклонил сообщение. "
                "Повторная отправка не выполняется."
            )
            raise
        except NetworkError:
            if attempt == max_attempts:
                logger.exception(
                    "Не удалось отправить сообщение в Telegram "
                    "после %s попыток.",
                    max_attempts,
                )
                raise

            delay = 2 ** attempt

            logger.warning(
                "Сетевая ошибка Telegram. "
                "Повтор через %s секунд. Попытка %s/%s.",
                delay,
                attempt,
                max_attempts,
            )

            await asyncio.sleep(delay)

    return False


# ==========================================
# ПРОВЕРКА ПОЛЬЗОВАТЕЛЯ
# ==========================================

def authorized(update):

    chat = update.effective_chat

    return chat is not None and chat.id == CHAT_ID


# ==========================================
# КОМАНДА START
# ==========================================

async def start_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):

    if not authorized(update):
        return
        logger.info("Получена команда /start в Telegram.")

    await update.message.reply_text(
        "🤖 TRADING ASSISTANT\n\n"
        "Панель управления торговым ботом.\n\n"
        "Выбери нужное действие:",
        reply_markup=get_keyboard()
    )


# ==========================================
# СТАТИСТИКА ТОРГОВЛИ
# ==========================================

async def show_statistics(query):

    stats = get_stats()

    message = (
        "📈 СТАТИСТИКА ВИРТУАЛЬНОЙ ТОРГОВЛИ\n\n"
        f"Всего сделок: {stats['total']}\n"
        f"🟢 Take Profit: {stats['tp']}\n"
        f"🔴 Stop Loss: {stats['sl']}\n"
        f"🟡 Открытых сделок: {stats['open']}\n"
        f"Закрытых сделок: {stats['closed']}\n\n"
        f"Процент успешных: {stats['winrate']:.1f}%\n\n"
        "ℹ️ Статистика виртуальных сделок."
    )

    await query.message.reply_text(message)


# ==========================================
# ИСТОРИЯ СДЕЛОК
# ==========================================

async def show_history(query):

    trades = get_recent(10)

    if not trades:

        await query.message.reply_text(
            "📋 История сделок пока пуста."
        )
        return

    message = "📋 ПОСЛЕДНИЕ 10 СДЕЛОК\n\n"

    for trade in trades:

        (
            trade_id,
            symbol,
            signal,
            entry,
            sl,
            tp,
            status,
            result,
            created_at
        ) = trade

        if result == "TP":
            result_text = "🟢 TAKE PROFIT"
        elif result == "SL":
            result_text = "🔴 STOP LOSS"
        elif status == "OPEN":
            result_text = "🟡 ОТКРЫТА"
        else:
            result_text = str(result or status)

        try:
            date_text = datetime.fromisoformat(
                created_at
            ).strftime("%d.%m.%Y %H:%M")
        except (ValueError, TypeError):
            date_text = str(created_at)

        message += (
            f"№ {trade_id} | {symbol} | {signal}\n"
            f"Вход: {float(entry):.2f} USDT\n"
            f"Stop Loss: {float(sl):.2f} USDT\n"
            f"Take Profit: {float(tp):.2f} USDT\n"
            f"Результат: {result_text}\n"
            f"Дата: {date_text}\n"
            "----------------------\n"
        )

    await query.message.reply_text(message)


# ==========================================
# ОБРАБОТКА КНОПОК
# ==========================================

async def button_handler(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):

    global monitoring_enabled
    global analysis_requested

    query = update.callback_query

    if not authorized(update):
        await query.answer("Доступ запрещён.")
        return

    await query.answer()

    if query.data == "analyze":

        analysis_requested = True
        logger.info("Пользователь запросил ручной анализ рынка.")

        await query.message.reply_text(
            "📊 Запрос анализа принят.\n"
            "Ожидай результат."
        )

    elif query.data == "start":

        monitoring_enabled = True
        logger.info("Мониторинг включён через Telegram.")

        await query.message.reply_text(
            "🟢 Мониторинг запущен."
        )

    elif query.data == "stop":

        monitoring_enabled = False
        logger.info("Мониторинг выключен через Telegram.")

        await query.message.reply_text(
            "🔴 Мониторинг остановлен.\n"
            "Для продолжения нажми кнопку запуска."
        )

    elif query.data == "levels":

        if last_analysis is None:

            await query.message.reply_text(
                "Пока нет данных анализа."
            )

        else:

            levels = last_analysis.get("levels")

            if not levels:

                await query.message.reply_text(
                    "🎯 Сейчас нет активных торговых уровней."
                )

            else:

                message = (
                    "🎯 УРОВНИ СДЕЛКИ\n\n"
                    f"Монета: {last_analysis['symbol']}\n"
                    f"Сигнал: {last_analysis['signal']}\n\n"
                    f"Вход: {float(levels['entry']):.2f} USDT\n"
                    f"Stop Loss: {float(levels['sl']):.2f} USDT\n"
                    f"Take Profit: {float(levels['tp']):.2f} USDT\n"
                    f"Risk/Reward: {float(levels['rr']):.2f}"
                )

                await query.message.reply_text(message)

    elif query.data == "stats":

        logger.info("Запрошена статистика виртуальной торговли.")
        await show_statistics(query)

    elif query.data == "history":

        logger.info("Запрошена история виртуальных сделок.")
        await show_history(query)


# ==========================================
# ПЕРЕДАЧА ДАННЫХ ИЗ MAIN.PY
# ==========================================

def set_last_analysis(data):

    global last_analysis

    last_analysis = data


def get_control_state():

    return monitoring_enabled, analysis_requested


def consume_analysis_request():

    global analysis_requested

    requested = analysis_requested
    analysis_requested = False

    return requested


# ==========================================
# ЗАПУСК TELEGRAM
# ==========================================


async def start_telegram_bot():
    """Запускает Telegram и очищает ресурсы при ошибке запуска."""

    application = (
        Application.builder()
        .token(BOT_TOKEN)
        .build()
    )

    application.add_handler(
        CommandHandler("start", start_command)
    )

    application.add_handler(
        CallbackQueryHandler(button_handler)
    )

    try:
        await application.initialize()
        await application.start()
        await application.updater.start_polling()

        logger.info("Telegram-бот успешно запущен и начал получать обновления.")
        print("✅ Telegram управление подключено!")

        return application

    except BaseException:
        # Если запуск прервался, освобождаем уже запущенные ресурсы.
        try:
            await stop_telegram_bot(application)
        except BaseException:
            pass

        raise


async def stop_telegram_bot(application):
    """Корректно останавливает запущенное Telegram-приложение."""

    updater = application.updater

    try:
        if updater is not None and updater.running:
            await updater.stop()
            logger.info("Telegram polling остановлен.")

        if application.running:
            await application.stop()
            logger.info("Telegram-приложение остановлено.")

        await application.shutdown()
        logger.info("Telegram успешно отключён.")

    except Exception:
        logger.exception("Ошибка при остановке Telegram-приложения.")
        raise
