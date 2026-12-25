"""Портфельный бэктест для нескольких спотовых монет."""

from collections import defaultdict
import math
from numbers import Integral


INITIAL_BALANCE = 10_000.0
POSITION_SIZE = 0.10
MAX_OPEN_POSITIONS = 5


class PortfolioBacktest:
    def __init__(
        self,
        initial_balance=INITIAL_BALANCE,
        position_size=POSITION_SIZE,
        max_open_positions=MAX_OPEN_POSITIONS,
    ):
        try:
            initial_balance = float(initial_balance)
            position_size = float(position_size)
        except (TypeError, ValueError, OverflowError) as exc:
            raise ValueError("Invalid portfolio parameters") from exc

        if not math.isfinite(initial_balance) or initial_balance <= 0:
            raise ValueError("Initial balance must be finite and positive")
        if not math.isfinite(position_size) or not 0 < position_size <= 1:
            raise ValueError("Position size must be finite and between 0 and 1")
        if (
            isinstance(max_open_positions, bool)
            or not isinstance(max_open_positions, Integral)
            or max_open_positions < 1
        ):
            raise ValueError("Maximum open positions must be a positive integer")

        self.initial_balance = initial_balance
        self.position_size = position_size
        self.max_open_positions = int(max_open_positions)

        self.cash = float(initial_balance)
        self.open_positions = {}
        self.closed_trades = []
        self.equity_curve = [
            {"time": None, "equity": float(initial_balance)}
        ]
        self.skipped_trades = 0

    @property
    def equity(self):
        invested = 0.0
        for position in self.open_positions.values():
            allocation = position["allocation"]
            entry_price = position.get("entry_price")
            mark_price = position.get("mark_price")

            if (
                entry_price is not None
                and mark_price is not None
                and entry_price > 0
            ):
                invested += allocation * mark_price / entry_price
            else:
                invested += allocation

        return self.cash + invested

    @property
    def total_return(self):
        return (self.equity / self.initial_balance - 1) * 100

    @property
    def max_drawdown(self):
        peak = self.initial_balance
        worst = 0.0

        for point in self.equity_curve:
            value = point["equity"]
            peak = max(peak, value)

            if peak > 0:
                drawdown = (peak - value) / peak * 100
                worst = max(worst, drawdown)

        return worst

    def _record_equity(self, timestamp):
        self.equity_curve.append({
            "time": timestamp,
            "equity": self.equity,
        })

    def run(self, trades):
        """
        trades — список завершённых сделок из backtest.py.

        Обрабатываем события по времени:
        1. Сначала закрываем позиции.
        2. Затем рассматриваем новые входы.
        Это консервативно обрабатывает события с одинаковым временем.
        """
        self.cash = self.initial_balance
        self.open_positions = {}
        self.closed_trades = []
        self.equity_curve = [
            {"time": None, "equity": self.initial_balance}
        ]
        self.skipped_trades = 0

        events = defaultdict(lambda: {"entries": [], "exits": [], "marks": []})

        for trade in trades:
            required = (
                "symbol",
                "entry_time",
                "exit_time",
                "return_percent",
            )
            missing = [key for key in required if key not in trade]
            if missing:
                raise ValueError(
                    f"В сделке отсутствуют поля: {', '.join(missing)}"
                )

            symbol = str(trade["symbol"]).strip()

            if not symbol:
                raise ValueError("Trade symbol cannot be empty")

            for field in ("entry_time", "exit_time"):
                value = trade[field]
                if isinstance(value, bool) or not isinstance(value, Integral):
                    raise ValueError(f"{field} must be an integer")

            entry_time = int(trade["entry_time"])
            exit_time = int(trade["exit_time"])

            try:
                return_percent = float(trade["return_percent"])
            except (TypeError, ValueError, OverflowError) as exc:
                raise ValueError("Invalid trade return") from exc

            if not math.isfinite(return_percent):
                raise ValueError("Trade return must be finite")

            if exit_time <= entry_time:
                raise ValueError(
                    f"{symbol}: время закрытия должно быть позже входа"
                )
            if return_percent <= -100:
                raise ValueError(
                    f"{symbol}: доходность не может быть -100% или ниже"
                )

            normalized = dict(trade)
            normalized["symbol"] = symbol
            normalized["entry_time"] = entry_time
            normalized["exit_time"] = exit_time
            normalized["return_percent"] = return_percent

            events[entry_time]["entries"].append(normalized)
            events[exit_time]["exits"].append(normalized)

            entry_price = normalized.get("entry_price")
            if entry_price is not None:
                try:
                    entry_price = float(entry_price)
                except (TypeError, ValueError, OverflowError) as exc:
                    raise ValueError("Invalid trade entry price") from exc
                if not math.isfinite(entry_price) or entry_price <= 0:
                    raise ValueError("Trade entry price must be finite and positive")
                normalized["entry_price"] = entry_price

            marks = normalized.get("mark_prices", [])
            if not isinstance(marks, list):
                raise ValueError("mark_prices must be a list")
            if marks and entry_price is None:
                raise ValueError("entry_price is required when mark_prices are provided")

            normalized_marks = []
            previous_mark_time = entry_time
            for mark in marks:
                if not isinstance(mark, dict) or "time" not in mark or "price" not in mark:
                    raise ValueError("Each mark must contain time and price")

                mark_time = mark["time"]
                if isinstance(mark_time, bool) or not isinstance(mark_time, Integral):
                    raise ValueError("Mark time must be an integer")
                mark_time = int(mark_time)

                try:
                    mark_price = float(mark["price"])
                except (TypeError, ValueError, OverflowError) as exc:
                    raise ValueError("Invalid mark price") from exc

                if not math.isfinite(mark_price) or mark_price <= 0:
                    raise ValueError("Mark price must be finite and positive")
                if mark_time <= previous_mark_time or mark_time > exit_time:
                    raise ValueError("Mark times must increase and be after entry, no later than exit")

                normalized_mark = {"time": mark_time, "price": mark_price}
                normalized_marks.append(normalized_mark)
                events[mark_time]["marks"].append((normalized, mark_price))
                previous_mark_time = mark_time

            normalized["mark_prices"] = normalized_marks
            normalized["entry_price"] = entry_price

        for timestamp in sorted(events):
            event = events[timestamp]

            # Сначала закрываем позиции.
            # Apply completed-candle marks before exits at the same timestamp.
            for trade, mark_price in sorted(
                event["marks"],
                key=lambda item: item[0]["symbol"],
            ):
                symbol = trade["symbol"]
                position = self.open_positions.get(symbol)
                if position is None or position["trade"] is not trade:
                    continue
                position["mark_price"] = mark_price

            if event["marks"]:
                self._record_equity(timestamp)

            for trade in sorted(
                event["exits"],
                key=lambda item: item["symbol"],
            ):
                symbol = trade["symbol"]
                position = self.open_positions.get(symbol)

                # ?? ????????? ??????? ???????? ??????????? ??????.
                if position is None or position["trade"] is not trade:
                    continue

                self.open_positions.pop(symbol)
                allocation = position["allocation"]
                result = allocation * (
                    1 + trade["return_percent"] / 100
                )

                self.cash += result

                completed = dict(trade)
                completed["allocated"] = allocation
                completed["pnl"] = result - allocation
                completed["balance_after"] = self.equity
                self.closed_trades.append(completed)

            # Затем открываем новые позиции.
            for trade in sorted(
                event["entries"],
                key=lambda item: item["symbol"],
            ):
                symbol = trade["symbol"]

                if symbol in self.open_positions:
                    self.skipped_trades += 1
                    continue

                if len(self.open_positions) >= self.max_open_positions:
                    self.skipped_trades += 1
                    continue

                allocation = self.equity * self.position_size
                allocation = min(allocation, self.cash)

                if allocation <= 0:
                    self.skipped_trades += 1
                    continue

                self.cash -= allocation

                entry_price = trade.get("entry_price")
                self.open_positions[symbol] = {
                    "allocation": allocation,
                    "trade": trade,
                    "entry_price": entry_price,
                    "mark_price": entry_price,
                }

            self._record_equity(timestamp)

        return self.report()

    def report(self):
        wins = sum(
            trade["pnl"] > 0 for trade in self.closed_trades
        )
        losses = sum(
            trade["pnl"] < 0 for trade in self.closed_trades
        )

        return {
            "initial_balance": self.initial_balance,
            "final_equity": self.equity,
            "total_return": self.total_return,
            "max_drawdown": self.max_drawdown,
            "trades": len(self.closed_trades),
            "wins": wins,
            "losses": losses,
            "win_rate": (
                wins / len(self.closed_trades) * 100
                if self.closed_trades else 0.0
            ),
            "skipped_trades": self.skipped_trades,
            "open_positions": len(self.open_positions),
            "cash": self.cash,
        }


def run_portfolio_backtests(
    all_results,
    horizons=(5, 10, 20),
    initial_balance=INITIAL_BALANCE,
    position_size=POSITION_SIZE,
    max_open_positions=MAX_OPEN_POSITIONS,
):
    """Объединяет сделки всех успешных монет и тестирует общий портфель."""
    reports = {}

    for horizon in horizons:
        all_trades = []
        successful_coins = 0
        failed_coins = 0

        for item in all_results:
            if item.get("status") != "OK":
                failed_coins += 1
                continue

            coin_trades = item.get("portfolio_trades", {}).get(horizon)
            if coin_trades is None:
                failed_coins += 1
                continue

            successful_coins += 1
            all_trades.extend(coin_trades)

        engine = PortfolioBacktest(
            initial_balance=initial_balance,
            position_size=position_size,
            max_open_positions=max_open_positions,
        )

        report = engine.run(all_trades)
        report["horizon"] = horizon
        report["successful_coins"] = successful_coins
        report["failed_coins"] = failed_coins
        report["source_trades"] = len(all_trades)

        reports[horizon] = report

    return reports


def print_portfolio_report(reports):
    print("\n" + "=" * 72)
    print("ОБЩИЙ ПОРТФЕЛЬНЫЙ БЭКТЕСТ")
    print("=" * 72)
    print(f"Начальный капитал: {INITIAL_BALANCE:.2f} USDT")
    print(f"Размер позиции: {POSITION_SIZE * 100:.1f}% капитала")
    print(f"Лимит открытых позиций: {MAX_OPEN_POSITIONS}")
    print("Плечо: нет")
    print("Комиссии и проскальзывание уже учтены в сделках backtest.py")

    for horizon, data in reports.items():
        print("\n" + "-" * 72)
        print(f"ГОРИЗОНТ: {horizon} ЧАСОВ")
        print("-" * 72)
        print(f"Успешно обработано монет: {data['successful_coins']}")
        print(f"Монет с ошибками/без данных: {data['failed_coins']}")
        print(f"Сделок на входе в портфель: {data['source_trades']}")
        print(f"Исполнено сделок: {data['trades']}")
        print(f"Пропущено сделок: {data['skipped_trades']}")
        print(f"Прибыльных: {data['wins']}")
        print(f"Убыточных: {data['losses']}")
        print(f"Win rate: {data['win_rate']:.2f}%")
        print(f"Начальный капитал: {data['initial_balance']:.2f} USDT")
        print(f"Итоговый капитал: {data['final_equity']:.2f} USDT")
        print(f"Общая доходность: {data['total_return']:.2f}%")
        print(f"Максимальная просадка: {data['max_drawdown']:.2f}%")
        print(f"Свободные средства: {data['cash']:.2f} USDT")
        print(f"Открытых позиций в конце: {data['open_positions']}")

    print("\nПортфельный тест завершён.")
    print("Это историческая симуляция, а не прогноз будущей доходности.")


if __name__ == "__main__":
    from backtest import HORIZONS, run_backtest

    results = run_backtest()
    portfolio_reports = run_portfolio_backtests(
        results,
        horizons=HORIZONS,
    )
    print_portfolio_report(portfolio_reports)
