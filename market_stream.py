
import logging
import math
import threading
import time

from pybit.unified_trading import WebSocket


logger = logging.getLogger("marketflow")


class MarketStream:
    """
    Получение актуальной цены Bybit Spot через публичный WebSocket.
    Автоматически обнаруживает зависание потока и переподключается.
    Реальные ордера не выставляются.
    """

    def __init__(
        self,
        symbol="BTCUSDT",
        testnet=False,
        stale_after=5.0,
        reconnect_delay=5.0,
        startup_timeout=15.0,
    ):
        if not isinstance(symbol, str) or not symbol.strip():
            raise ValueError("Торговая пара не может быть пустой.")

        for name, value in (
            ("stale_after", stale_after),
            ("reconnect_delay", reconnect_delay),
            ("startup_timeout", startup_timeout),
        ):
            if (
                isinstance(value, bool)
                or not isinstance(value, (int, float))
                or not math.isfinite(value)
                or value <= 0
            ):
                raise ValueError(
                    f"{name} должен быть конечным числом больше нуля."
                )

        self.symbol = symbol.strip().upper()
        self.testnet = testnet
        self.stale_after = float(stale_after)
        self.reconnect_delay = float(reconnect_delay)
        self.startup_timeout = float(startup_timeout)

        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._thread = None
        self._ws = None

        self._last_price = None
        self._last_update = None
        self._last_error = None
        self._reconnect_count = 0

    def _on_message(self, message):
        """Обрабатывает сообщение с тикером."""

        try:
            if not isinstance(message, dict):
                return

            data = message.get("data")

            if isinstance(data, list):
                if not data:
                    return
                data = data[0]

            if not isinstance(data, dict):
                return

            if data.get("symbol") != self.symbol:
                return

            price = float(data.get("lastPrice"))

            if not math.isfinite(price) or price <= 0:
                return

            with self._lock:
                first_update = self._last_update is None

                self._last_price = price
                self._last_update = time.monotonic()
                self._last_error = None

            # Записываем только первое получение цены после подключения,
            # а не каждое обновление WebSocket.
            if first_update:
                logger.info(
                    "WebSocket подключён. Получена актуальная цена %s: %.8f",
                    self.symbol,
                    price,
                )

        except (TypeError, ValueError, OverflowError):
            return

    def _run(self):
        """Подключается к WebSocket и контролирует свежесть данных."""

        while not self._stop_event.is_set():
            ws = None
            connection_started = time.monotonic()

            try:
                logger.info(
                    "Подключение WebSocket Bybit Spot: %s",
                    self.symbol,
                )

                ws = WebSocket(
                    channel_type="spot",
                    testnet=self.testnet,
                    ping_interval=20,
                    ping_timeout=10,
                    retries=10,
                    restart_on_error=True,
                )

                with self._lock:
                    self._ws = ws
                    self._last_update = None
                    self._last_price = None
                    self._last_error = None

                ws.ticker_stream(
                    symbol=self.symbol,
                    callback=self._on_message,
                )

                while not self._stop_event.wait(1.0):
                    now = time.monotonic()

                    with self._lock:
                        last_update = self._last_update

                    if last_update is None:
                        if now - connection_started > self.startup_timeout:
                            raise TimeoutError(
                                "WebSocket не прислал первую цену за отведённое время."
                            )

                    elif now - last_update > self.stale_after:
                        raise TimeoutError(
                            "WebSocket перестал присылать свежие цены."
                        )

            except Exception as error:
                with self._lock:
                    self._last_error = str(error)

                if not self._stop_event.is_set():
                    logger.warning(
                        "WebSocket %s: соединение потеряно или данные устарели: %s",
                        self.symbol,
                        error,
                        exc_info=True,
                    )

            finally:
                if ws is not None:
                    try:
                        ws.exit()
                    except Exception:
                        logger.debug(
                            "Ошибка при закрытии WebSocket.",
                            exc_info=True,
                        )

                with self._lock:
                    if self._ws is ws:
                        self._ws = None

                    if not self._stop_event.is_set():
                        self._reconnect_count += 1
                        reconnect_count = self._reconnect_count
                    else:
                        reconnect_count = self._reconnect_count

                if not self._stop_event.is_set():
                    logger.info(
                        "Повторное подключение WebSocket %s. Попытка №%s.",
                        self.symbol,
                        reconnect_count,
                    )

            if not self._stop_event.is_set():
                self._stop_event.wait(self.reconnect_delay)

        logger.info("Поток WebSocket %s завершён.", self.symbol)

    def start(self):
        """Запускает WebSocket в фоновом потоке."""

        if self._thread is not None and self._thread.is_alive():
            return False

        self._stop_event.clear()

        self._thread = threading.Thread(
            target=self._run,
            name=f"MarketStream-{self.symbol}",
            daemon=True,
        )
        self._thread.start()

        logger.info("Запущен поток MarketStream: %s.", self.symbol)

        return True

    def get_latest_price(self):
        """Возвращает последнюю свежую цену или None."""

        with self._lock:
            if self._last_price is None or self._last_update is None:
                return None

            age = time.monotonic() - self._last_update

            if age > self.stale_after:
                return None

            return self._last_price

    def is_connected(self):
        """Проверяет наличие свежих данных."""

        return self.get_latest_price() is not None

    def get_status(self):
        """Возвращает текущее состояние потока."""

        with self._lock:
            age = None

            if self._last_update is not None:
                age = time.monotonic() - self._last_update

            fresh = (
                self._last_price is not None
                and age is not None
                and age <= self.stale_after
            )

            return {
                "symbol": self.symbol,
                "connected": fresh,
                "price": self._last_price if fresh else None,
                "last_update_age": age,
                "last_error": self._last_error,
                "reconnect_count": self._reconnect_count,
                "thread_alive": (
                    self._thread is not None
                    and self._thread.is_alive()
                ),
            }

    def stop(self):
        """Останавливает WebSocket и фоновый поток."""

        self._stop_event.set()

        thread = self._thread

        if thread is not None and thread.is_alive():
            thread.join(timeout=10)

        stopped = thread is None or not thread.is_alive()

        if stopped:
            logger.info("MarketStream %s успешно остановлен.", self.symbol)
        else:
            logger.error(
                "Не удалось полностью остановить MarketStream %s.",
                self.symbol,
            )

        return stopped


if __name__ == "__main__":
    stream = MarketStream("BTCUSDT")

    try:
        print("Запускаем WebSocket...")
        stream.start()

        for _ in range(30):
            time.sleep(1)
            print(stream.get_status())

    except KeyboardInterrupt:
        print("Получена команда остановки.")

    finally:
        print("Остановка:", stream.stop())
