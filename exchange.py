
import math

import pandas as pd
from pybit.unified_trading import HTTP


class Exchange:
    """
    Подключение к публичным рыночным данным Bybit SPOT.
    Получение цен, свечей и списка ликвидных USDT-пар.
    Реальные ордера не выставляются.
    """

    CATEGORY = "spot"

    # Не рассматриваем стейблкоины как самостоятельные торговые активы.
    EXCLUDED_BASE_COINS = {
        "USDT", "USDC", "DAI", "FDUSD", "TUSD",
        "USDE", "USDD", "USDP", "PYUSD"
    }

    def __init__(self):
        self.session = HTTP(
            testnet=False,
            force_retry=True,
            max_retries=3,
            retry_delay=3,
                )

    def get_price(self, symbol):
        result = self.session.get_tickers(
            category=self.CATEGORY,
            symbol=symbol
        )

        if not isinstance(result, dict):
            raise ValueError(f"Некорректный ответ Bybit для {symbol}")

        result_data = result.get("result")

        if not isinstance(result_data, dict):
            raise ValueError(f"Некорректный ответ Bybit для {symbol}")

        items = result_data.get("list")

        if not isinstance(items, list) or not items:
            raise ValueError(f"Bybit не вернул цену для {symbol}")

        if not isinstance(items[0], dict):
            raise ValueError(f"Некорректная цена для {symbol}")

        try:
            price = float(items[0]["lastPrice"])
        except (KeyError, TypeError, ValueError):
            raise ValueError(
                f"Некорректная цена для {symbol}"
            ) from None

        if not math.isfinite(price) or price <= 0:
            raise ValueError(
                f"Некорректная цена для {symbol}"
            )

        return price


    def get_candles(self, symbol, interval="60", limit=200):
        result = self.session.get_kline(
            category=self.CATEGORY,
            symbol=symbol,
            interval=interval,
            limit=limit
        )

        rows = result.get("result", {}).get("list", [])

        if not rows:
            raise ValueError(f"Bybit не вернул свечи для {symbol}")

        df = pd.DataFrame(
            rows,
            columns=[
                "time", "open", "high", "low",
                "close", "volume", "turnover"
            ]
        )

        # Bybit возвращает свечи от новых к старым.
        df = df.iloc[::-1].reset_index(drop=True)

        numeric_columns = [
            "open", "high", "low", "close",
            "volume", "turnover"
        ]

        for column in numeric_columns:
            df[column] = df[column].astype(float)

        df["time"] = df["time"].astype("int64")

        return df

    def get_top_spot_symbols(
        self,
        limit=20,
        min_turnover=5_000_000,
        max_spread_percent=0.3
    ):
        """
        Возвращает наиболее ликвидные USDT-пары Bybit Spot.

        limit: сколько монет вернуть.
        min_turnover: минимальный оборот за 24 часа в USDT.
        max_spread_percent: максимально допустимый спред в процентах.
        """

        if not 1 <= int(limit) <= 100:
            raise ValueError("Количество монет должно быть от 1 до 100.")

        # Получаем список доступных спотовых инструментов.
        instruments = []
        cursor = None

        while True:
            params = {
                "category": self.CATEGORY,
                "limit": 1000
            }

            if cursor:
                params["cursor"] = cursor

            response = self.session.get_instruments_info(**params)

            result = response.get("result", {})
            instruments.extend(result.get("list", []))

            cursor = result.get("nextPageCursor")

            if not cursor:
                break

        # Получаем рыночную статистику всех SPOT-пар.
        ticker_response = self.session.get_tickers(
            category=self.CATEGORY
        )

        tickers = ticker_response.get("result", {}).get("list", [])

        ticker_map = {
            item["symbol"]: item
            for item in tickers
        }

        candidates = []

        for instrument in instruments:
            symbol = instrument.get("symbol", "")
            base_coin = instrument.get("baseCoin", "")
            quote_coin = instrument.get("quoteCoin", "")
            status = instrument.get("status", "")

            if quote_coin != "USDT":
                continue

            if status != "Trading":
                continue

            if base_coin in self.EXCLUDED_BASE_COINS:
                continue

            if not symbol.endswith("USDT"):
                continue

            # Исключаем некоторые токены с плечом и обратной динамикой.
            excluded_suffixes = (
                "2LUSDT", "2SUSDT", "3LUSDT", "3SUSDT",
                "5LUSDT", "5SUSDT", "UPUSDT", "DOWNUSDT",
                "BULLUSDT", "BEARUSDT"
            )

            if symbol.endswith(excluded_suffixes):
                continue

            ticker = ticker_map.get(symbol)

            if not ticker:
                continue

            try:
                turnover = float(ticker.get("turnover24h", 0))
                last_price = float(ticker.get("lastPrice", 0))
                bid = float(ticker.get("bid1Price", 0))
                ask = float(ticker.get("ask1Price", 0))
            except (TypeError, ValueError):
                continue

            if turnover < min_turnover:
                continue

            if last_price <= 0 or bid <= 0 or ask <= 0:
                continue

            spread_percent = ((ask - bid) / last_price) * 100

            if spread_percent < 0 or spread_percent > max_spread_percent:
                continue

            candidates.append({
                "symbol": symbol,
                "base_coin": base_coin,
                "price": last_price,
                "turnover24h": turnover,
                "spread_percent": spread_percent
            })

        # Сначала самые ликвидные пары.
        candidates.sort(
            key=lambda item: item["turnover24h"],
            reverse=True
        )

        return candidates[:int(limit)]
