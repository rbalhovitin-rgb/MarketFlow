"""Портфельный бэктест для нескольких спотовых монет."""

from collections import defaultdict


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
        if initial_balance <= 0:
            raise ValueError("Начальный капитал должен быть больше нуля")
        if not 0 < position_size <= 1:
            raise ValueError("Размер позиции должен быть от 0 до 1")
        if max_open_positions < 1:
            raise ValueError("Должна быть хотя бы одна открытая позиция")

        self.initial_balance = float(initial_balance)
        self.position_size = float(position_size)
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
        """Капитал: свободные деньги плюс вложенные суммы позиций."""
        invested = sum(
            position["allocation"]
            for position in self.open_positions.values()
        )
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

        events = defaultdict(lambda: {"entries": [], "exits": []})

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

            symbol = str(trade["symbol"])
            entry_time = int(trade["entry_time"])
            exit_time = int(trade["exit_time"])
            return_percent = float(trade["return_percent"])

            if not symbol:
                raise ValueError("У сделки не указан symbol")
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

        for timestamp in sorted(events):
            event = events[timestamp]

            # Сначала закрываем позиции.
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

                self.open_positions[symbol] = {
                    "allocation": allocation,
                    "trade": trade,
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
