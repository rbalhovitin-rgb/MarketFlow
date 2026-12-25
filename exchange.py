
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
        if (
            isinstance(limit, bool)
            or not isinstance(limit, int)
            or limit < 1
        ):
            raise ValueError("limit должен быть положительным целым числом")

        columns = [
            "time", "open", "high", "low",
            "close", "volume", "turnover"
        ]

        all_rows = []
        end = None
        seen_times = set()
        max_pages = 100

        for _ in range(max_pages):
            remaining = limit - len(seen_times)

            if remaining <= 0:
                break

            params = {
                "category": self.CATEGORY,
                "symbol": symbol,
                "interval": interval,
                "limit": min(remaining, 1000)
            }

            if end is not None:
                params["end"] = end

            response = self.session.get_kline(**params)

            if not isinstance(response, dict):
                raise ValueError("Некорректный ответ Bybit со свечами")

            result = response.get("result")

            if not isinstance(result, dict):
                raise ValueError("Некорректный ответ Bybit со свечами")

            rows = result.get("list")

            if not isinstance(rows, list):
                raise ValueError("Некорректный список свечей Bybit")

            if not rows:
                break

            page_times = []

            for row in rows:
                if not isinstance(row, (list, tuple)) or len(row) != 7:
                    raise ValueError("Некорректная структура свечи Bybit")

                try:
                    timestamp = int(row[0])
                except (TypeError, ValueError):
                    raise ValueError("Некорректное время свечи") from None

                page_times.append(timestamp)

                if timestamp not in seen_times:
                    seen_times.add(timestamp)
                    all_rows.append(row)

            oldest_time = min(page_times)

            if end is not None and oldest_time >= end:
                break

            end = oldest_time - 1

            if len(rows) < params["limit"] and len(seen_times) >= limit:
                break

        if not all_rows:
            raise ValueError(f"Bybit не вернул свечи для {symbol}")

        df = pd.DataFrame(all_rows, columns=columns)

        df = df.drop_duplicates(subset=["time"], keep="first")

        df["time"] = pd.to_numeric(df["time"], errors="raise").astype("int64")

        numeric_columns = [
            "open", "high", "low", "close",
            "volume", "turnover"
        ]

        for column in numeric_columns:
            df[column] = pd.to_numeric(df[column], errors="raise")

        df = df.sort_values("time").tail(limit).reset_index(drop=True)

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

        if (
            isinstance(limit, bool)
            or not isinstance(limit, int)
            or not 1 <= limit <= 100
        ):
            raise ValueError("limit должен быть целым числом от 1 до 100")

        if (
            isinstance(min_turnover, bool)
            or not isinstance(min_turnover, (int, float))
            or not math.isfinite(min_turnover)
            or min_turnover < 0
        ):
            raise ValueError("min_turnover должен быть конечным неотрицательным числом")

        if (
            isinstance(max_spread_percent, bool)
            or not isinstance(max_spread_percent, (int, float))
            or not math.isfinite(max_spread_percent)
            or max_spread_percent < 0
        ):
            raise ValueError("max_spread_percent должен быть конечным неотрицательным числом")


        # Получаем список доступных спотовых инструментов.
        instruments = []
        cursor = None
        seen_cursors = set()
        pages_loaded = 0
        max_pages = 20

        while True:
            if pages_loaded >= max_pages:
                raise ValueError(
                    "Превышено максимальное количество страниц Bybit"
                )
            params = {
                "category": self.CATEGORY,
                "limit": 1000
            }

            if cursor:
                params["cursor"] = cursor

            response = self.session.get_instruments_info(**params)
            pages_loaded += 1

            if not isinstance(response, dict):
                raise ValueError("Некорректный ответ Bybit со списком инструментов")

            result = response.get("result")

            if not isinstance(result, dict):
                raise ValueError("Некорректный ответ Bybit со списком инструментов")

            items = result.get("list")

            if not isinstance(items, list):
                raise ValueError("Некорректный список инструментов Bybit")

            if not all(isinstance(item, dict) for item in items):
                raise ValueError("Некорректные данные инструмента Bybit")

            instruments.extend(items)

            next_cursor = result.get("nextPageCursor")

            if next_cursor is not None:
                if not isinstance(next_cursor, str):
                    raise ValueError("Некорректный курсор пагинации Bybit")

                if next_cursor:
                    if next_cursor in seen_cursors:
                        raise ValueError(
                            "Bybit вернул повторяющийся курсор пагинации"
                        )

                    seen_cursors.add(next_cursor)

            cursor = next_cursor


            if not cursor:
                break

        # Получаем рыночную статистику всех SPOT-пар.

        ticker_response = self.session.get_tickers(
            category=self.CATEGORY
        )

        if not isinstance(ticker_response, dict):
            raise ValueError("Некорректный ответ Bybit с тикерами")

        ticker_result = ticker_response.get("result")

        if not isinstance(ticker_result, dict):
            raise ValueError("Некорректный ответ Bybit с тикерами")

        tickers = ticker_result.get("list")

        if not isinstance(tickers, list):
            raise ValueError("Некорректный список тикеров Bybit")

        if not all(
            isinstance(item, dict) and isinstance(item.get("symbol"), str)
            for item in tickers
        ):
            raise ValueError("Некорректные данные тикера Bybit")

        ticker_map = {
            item["symbol"]: item
            for item in tickers
        }


        candidates = []
        seen_symbols = set()
        excluded_suffixes = (
            "2LUSDT", "2SUSDT", "3LUSDT", "3SUSDT",
            "5LUSDT", "5SUSDT", "UPUSDT", "DOWNUSDT",
            "BULLUSDT", "BEARUSDT"
        )

        for instrument in instruments:
            symbol = instrument.get("symbol")
            base_coin = instrument.get("baseCoin")
            quote_coin = instrument.get("quoteCoin")
            status = instrument.get("status")

            if not all(
                isinstance(value, str) and value
                for value in (symbol, base_coin, quote_coin, status)
            ):
                continue

            if symbol != f"{base_coin}{quote_coin}":
                continue

            if quote_coin != "USDT":
                continue

            if status != "Trading":
                continue

            if base_coin in self.EXCLUDED_BASE_COINS:
                continue

            if not symbol.endswith("USDT"):
                continue

            if symbol.endswith(excluded_suffixes):
                continue

            if symbol in seen_symbols:
                continue

            seen_symbols.add(symbol)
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

            if not all(
                math.isfinite(value)
                for value in (turnover, last_price, bid, ask)
            ):
                continue

            if turnover < min_turnover:
                continue

            if last_price <= 0 or bid <= 0 or ask <= 0:
                continue

            if ask < bid:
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

        return candidates[:limit]
