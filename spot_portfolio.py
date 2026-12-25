import os
import sqlite3
import math
from contextlib import contextmanager
from datetime import datetime, timezone


DB_FOLDER = "data"
DB_NAME = os.path.join(DB_FOLDER, "spot_portfolio.db")

# Временная оценка комиссии для моделирования.
# Перед реальной торговлей её нужно заменить на фактическую ставку аккаунта Bybit.
DEFAULT_FEE_RATE = 0.001  # 0.1%


def _now():
    return datetime.now(timezone.utc).isoformat()


def _to_finite_float(value, name):
    """Безопасно преобразует значение в конечное число."""

    if isinstance(value, bool):
        raise ValueError(f"{name} должно быть числом")

    try:
        result = float(value)
    except (TypeError, ValueError, OverflowError):
        raise ValueError(f"{name} должно быть числом") from None

    if not math.isfinite(result):
        raise ValueError(f"{name} должно быть конечным числом")

    return result


@contextmanager
def _connect(db_path=DB_NAME):
    folder = os.path.dirname(db_path)
    if folder:
        os.makedirs(folder, exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    try:
        # sqlite3's "with conn" commits/rolls back, but does NOT close the file.
        with conn:
            yield conn
    finally:
        conn.close()


def init_portfolio(initial_balance=1000.0, db_path=DB_NAME):
    """Создаёт виртуальный кошелёк один раз; повторный запуск не сбрасывает баланс."""
    initial_balance = _to_finite_float(
        initial_balance,
        "Начальный баланс",
    )

    if not math.isfinite(initial_balance) or initial_balance <= 0:
        raise ValueError(
            "Начальный баланс должен быть конечным числом больше нуля."
        )

    with _connect(db_path) as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS wallet (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                initial_balance REAL NOT NULL,
                usdt_balance REAL NOT NULL,
                created_at TEXT NOT NULL
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS spot_trades (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                symbol TEXT NOT NULL,
                status TEXT NOT NULL,
                quote_spent REAL NOT NULL,
                base_quantity REAL NOT NULL,
                entry_price REAL NOT NULL,
                buy_fee REAL NOT NULL,
                stop_loss REAL,
                take_profit REAL,
                exit_price REAL,
                sell_fee REAL,
                pnl REAL,
                close_reason TEXT,
                created_at TEXT NOT NULL,
                closed_at TEXT
            )
        """)
        trade_columns = {
            row["name"] for row in conn.execute("PRAGMA table_info(spot_trades)").fetchall()
        }
        if "stop_loss" not in trade_columns:
            conn.execute("ALTER TABLE spot_trades ADD COLUMN stop_loss REAL")
        if "take_profit" not in trade_columns:
            conn.execute("ALTER TABLE spot_trades ADD COLUMN take_profit REAL")

        row = conn.execute("SELECT id FROM wallet WHERE id = 1").fetchone()
        if row is None:
            conn.execute(
                "INSERT INTO wallet (id, initial_balance, usdt_balance, created_at) "
                "VALUES (1, ?, ?, ?)",
                (initial_balance, initial_balance, _now())
            )


def get_wallet(db_path=DB_NAME):
    with _connect(db_path) as conn:
        row = conn.execute(
            "SELECT initial_balance, usdt_balance FROM wallet WHERE id = 1"
        ).fetchone()
        if row is None:
            raise RuntimeError("Портфель не создан. Сначала вызови init_portfolio().")

        open_row = conn.execute("""
            SELECT COUNT(*) AS count, COALESCE(SUM(base_quantity), 0) AS btc
            FROM spot_trades
            WHERE status = 'OPEN'
        """).fetchone()

        return {
            "initial_balance": float(row["initial_balance"]),
            "usdt_balance": float(row["usdt_balance"]),
            "open_positions": int(open_row["count"]),
            "btc_quantity": float(open_row["btc"])
        }


def buy_spot(
    symbol, price, budget=100.0, stop_loss=None, take_profit=None,
    fee_rate=DEFAULT_FEE_RATE, db_path=DB_NAME
):
    """Виртуально покупает монету на budget USDT, включая комиссию покупки."""
    price = _to_finite_float(price, "Цена")
    budget = _to_finite_float(budget, "Бюджет")
    fee_rate = _to_finite_float(fee_rate, "Комиссия")

    if not isinstance(symbol, str) or not symbol.strip():
        raise ValueError("Название торговой пары не может быть пустым.")

    symbol = symbol.strip().upper()

    if not all(math.isfinite(value) for value in (price, budget, fee_rate)):
        raise ValueError("Цена, бюджет и комиссия должны быть конечными числами.")
    if price <= 0 or budget <= 0:
        raise ValueError("Цена и сумма покупки должны быть больше нуля.")

    if not 0 <= fee_rate < 1:
        raise ValueError("Комиссия должна быть от 0 до 1 (доля, не проценты).")

    # Stop Loss и Take Profit должны задаваться вместе.
    if (stop_loss is None) != (take_profit is None):
        raise ValueError(
            "Нужно указать одновременно Stop Loss и Take Profit."
        )

    # Stop Loss должен находиться ниже цены покупки.
    if stop_loss is not None:
        stop_loss = _to_finite_float(
            stop_loss,
            "Stop Loss",
        )
        if not math.isfinite(stop_loss) or not 0 < stop_loss < price:
            raise ValueError(
                "Для SPOT Stop Loss должен быть конечным числом ниже цены покупки."
            )

    # Take Profit должен находиться выше цены покупки.
    if take_profit is not None:
        take_profit = _to_finite_float(
            take_profit,
            "Take Profit",
        )
        if not math.isfinite(take_profit) or take_profit <= price:
            raise ValueError(
                "Для SPOT Take Profit должен быть конечным числом выше цены покупки."
            )

    with _connect(db_path) as conn:
        wallet = conn.execute(
            "SELECT usdt_balance FROM wallet WHERE id = 1"
        ).fetchone()
        if wallet is None:
            raise RuntimeError("Портфель не создан. Сначала вызови init_portfolio().")

        existing = conn.execute(
            "SELECT id FROM spot_trades WHERE status = 'OPEN' LIMIT 1"
        ).fetchone()
        if existing:
            return {"status": "SKIPPED", "reason": "Уже есть открытая позиция.", "trade_id": existing["id"]}

        balance = _to_finite_float(
            wallet["usdt_balance"],
            "Баланс USDT",
        )

        if balance < 0:
            raise ValueError("Баланс USDT не может быть отрицательным.")
        if balance + 1e-9 < budget:
            return {"status": "SKIPPED", "reason": "Недостаточно свободных USDT."}

        buy_fee = budget * fee_rate
        net_quote = budget - buy_fee
        quantity = net_quote / price
        if not all(
            math.isfinite(value) and value > 0
            for value in (net_quote, quantity)
        ):
            raise ValueError("Некорректный результат расчёта покупки.")

        if not math.isfinite(buy_fee) or buy_fee < 0:
            raise ValueError("Некорректная комиссия покупки.")
        cursor_update = conn.execute(
            """
            UPDATE wallet
            SET usdt_balance = usdt_balance - ?
            WHERE id = 1 AND usdt_balance >= ?
            """,
            (budget, budget),
        )

        if cursor_update.rowcount != 1:
            raise RuntimeError(
                "Не удалось безопасно списать средства с виртуального кошелька."
            )
        cursor = conn.execute("""
            INSERT INTO spot_trades (
                symbol, status, quote_spent, base_quantity, entry_price,
                buy_fee, stop_loss, take_profit, created_at
            ) VALUES (?, 'OPEN', ?, ?, ?, ?, ?, ?, ?)
        """, (
            symbol, budget, quantity, price, buy_fee,
            stop_loss, take_profit, _now()
        ))

        return {
            "status": "BOUGHT",
            "trade_id": cursor.lastrowid,
            "symbol": symbol,
            "spent_usdt": budget,
            "buy_fee": buy_fee,
            "btc_quantity": quantity,
            "entry_price": price,
            "stop_loss": float(stop_loss) if stop_loss is not None else None,
            "take_profit": float(take_profit) if take_profit is not None else None
        }



def sell_open_position(price, reason="MANUAL", fee_rate=DEFAULT_FEE_RATE, db_path=DB_NAME):
    """Виртуально продаёт всю открытую позицию по текущей цене."""
    price = _to_finite_float(price, "Цена продажи")
    fee_rate = _to_finite_float(fee_rate, "Комиссия")

    if not math.isfinite(price) or not math.isfinite(fee_rate):
        raise ValueError("Цена продажи и комиссия должны быть конечными числами.")
    if price <= 0:
        raise ValueError("Цена продажи должна быть больше нуля.")
    if not 0 <= fee_rate < 1:
        raise ValueError("Комиссия должна быть от 0 до 1 (доля, не проценты).")

    with _connect(db_path) as conn:
        # Получаем блокировку записи до чтения открытой позиции.
        conn.execute("BEGIN IMMEDIATE")

        trade = conn.execute("""
            SELECT * FROM spot_trades
            WHERE status = 'OPEN'
            ORDER BY id DESC LIMIT 1
        """).fetchone()

        if trade is None:
            return {"status": "NO_POSITION", "reason": "Открытой позиции нет."}

        base_quantity = _to_finite_float(
            trade["base_quantity"],
            "Количество монет в позиции",
        )
        quote_spent = _to_finite_float(
            trade["quote_spent"],
            "Сумма покупки",
        )

        if base_quantity <= 0 or quote_spent <= 0:
            raise ValueError("Некорректные данные открытой позиции.")

        gross_proceeds = base_quantity * price
        sell_fee = gross_proceeds * fee_rate
        net_proceeds = gross_proceeds - sell_fee
        pnl = net_proceeds - quote_spent

        if not all(math.isfinite(value) for value in (
            gross_proceeds, sell_fee, net_proceeds, pnl
        )):
            raise ValueError("Переполнение или некорректный результат продажи.")

        if gross_proceeds <= 0 or net_proceeds <= 0 or sell_fee < 0:
            raise ValueError("Некорректная сумма продажи или комиссия.")

        # Сначала атомарно закрываем сделку.
        trade_update = conn.execute(
            """
            UPDATE spot_trades
            SET status = 'CLOSED',
                exit_price = ?,
                sell_fee = ?,
                pnl = ?,
                close_reason = ?,
                closed_at = ?
            WHERE id = ? AND status = 'OPEN'
            """,
            (price, sell_fee, pnl, str(reason), _now(), trade["id"]),
        )

        if trade_update.rowcount != 1:
            raise RuntimeError("Не удалось безопасно закрыть сделку.")

        # Начисляем средства только после успешного закрытия.
        wallet_update = conn.execute(
            """
            UPDATE wallet
            SET usdt_balance = usdt_balance + ?
            WHERE id = 1
            """,
            (net_proceeds,),
        )

        if wallet_update.rowcount != 1:
            raise RuntimeError(
                "Не удалось безопасно пополнить виртуальный кошелёк."
            )

        return {
            "status": "SOLD",
            "trade_id": int(trade["id"]),
            "symbol": trade["symbol"],
            "quantity": float(trade["base_quantity"]),
            "entry_price": float(trade["entry_price"]),
            "exit_price": price,
            "sell_fee": sell_fee,
            "pnl": pnl,
            "reason": str(reason),
        }





def check_position_exit(
    high,
    low,
    fee_rate=DEFAULT_FEE_RATE,
    db_path=DB_NAME,
    open_price=None,
):
    """Проверяет закрытую свечу и виртуально исполняет SL/TP.

    Если свеча открылась ниже Stop Loss, стоп исполняется по цене открытия
    (моделирование проскальзывания при гэпе вниз).

    Take Profit исполняется по заданному уровню: это консервативная модель,
    которая не приписывает дополнительную прибыль при гэпе вверх.

    Если open_price не передан, сохраняется прежнее поведение для обратной
    совместимости со старым кодом и тестами.
    """

    high = _to_finite_float(high, "High")
    low = _to_finite_float(low, "Low")
    fee_rate = _to_finite_float(fee_rate, "Комиссия")

    if open_price is not None:
        open_price = _to_finite_float(open_price, "Open")
        if open_price <= 0:
            raise ValueError("Цена открытия свечи должна быть больше нуля.")

    if high <= 0 or low <= 0 or low > high:
        raise ValueError("Некорректные значения high/low.")

    if open_price is not None and not low <= open_price <= high:
        raise ValueError("Цена открытия должна находиться между low и high.")

    if not 0 <= fee_rate < 1:
        raise ValueError("Некорректная комиссия.")

    with _connect(db_path) as conn:
        trade = conn.execute("""
            SELECT id, entry_price, stop_loss, take_profit
            FROM spot_trades
            WHERE status = 'OPEN'
            ORDER BY id DESC LIMIT 1
        """).fetchone()

    if trade is None:
        return None

    if trade["stop_loss"] is None or trade["take_profit"] is None:
        return None

    entry_price = _to_finite_float(
        trade["entry_price"],
        "Цена покупки",
    )

    sl = _to_finite_float(trade["stop_loss"], "Stop Loss")
    tp = _to_finite_float(trade["take_profit"], "Take Profit")

    if not 0 < sl < entry_price < tp:
        raise ValueError(
            "Уровни должны соответствовать условию: "
            "Stop Loss < цена покупки < Take Profit."
        )

    # Приоритет Stop Loss сохраняется, если в одной свече задеты оба уровня.
    if low <= sl:
        # Если рынок открылся ниже стопа, используем цену открытия,
        # а не недостижимый старый уровень Stop Loss.
        execution_price = (
            min(sl, open_price) if open_price is not None else sl
        )
        return sell_open_position(
            execution_price,
            reason="STOP_LOSS",
            fee_rate=fee_rate,
            db_path=db_path,
        )

    if high >= tp:
        return sell_open_position(
            tp,
            reason="TAKE_PROFIT",
            fee_rate=fee_rate,
            db_path=db_path,
        )

    return None


def check_position_exit_price(
    price,
    fee_rate=DEFAULT_FEE_RATE,
    db_path=DB_NAME,
):
    """Проверяет SL/TP по текущей рыночной цене.

    Stop Loss исполняется по текущей полученной цене,
    чтобы учитывать возможное проскальзывание.

    Take Profit исполняется строго по заданному уровню,
    не завышая виртуальную прибыль.
    """
    price = _to_finite_float(price, "Текущая цена")
    fee_rate = _to_finite_float(fee_rate, "Комиссия")

    if not math.isfinite(price) or price <= 0:
        raise ValueError("Текущая цена должна быть конечной и больше нуля.")

    if not math.isfinite(fee_rate) or not 0 <= fee_rate < 1:
        raise ValueError("Некорректная комиссия.")

    with _connect(db_path) as conn:
        trade = conn.execute("""
            SELECT id, entry_price, stop_loss, take_profit
            FROM spot_trades
            WHERE status = 'OPEN'
            ORDER BY id DESC LIMIT 1
        """).fetchone()

    if trade is None:
        return None

    if trade["stop_loss"] is None or trade["take_profit"] is None:
        return None

    entry_price = _to_finite_float(
        trade["entry_price"],
        "Цена покупки",
    )
    sl = _to_finite_float(trade["stop_loss"], "Stop Loss")
    tp = _to_finite_float(trade["take_profit"], "Take Profit")

    if not 0 < sl < entry_price < tp:
        raise ValueError(
            "Уровни должны соответствовать условию: "
            "Stop Loss < цена покупки < Take Profit."
        )

    if price <= sl:
        return sell_open_position(
            price,
            reason="STOP_LOSS",
            fee_rate=fee_rate,
            db_path=db_path,
        )

    if price >= tp:
        return sell_open_position(
            tp,
            reason="TAKE_PROFIT",
            fee_rate=fee_rate,
            db_path=db_path,
        )

    return None



def get_trade_history(limit=20, db_path=DB_NAME):
    """Возвращает историю сделок в порядке от новых к старым."""

    if isinstance(limit, bool) or not isinstance(limit, int):
        raise ValueError("Лимит истории должен быть целым числом.")

    if limit < 1:
        raise ValueError("Лимит истории должен быть больше нуля.")

    with _connect(db_path) as conn:
        rows = conn.execute("""
            SELECT id, symbol, status, quote_spent, base_quantity,
                   entry_price, stop_loss, take_profit, exit_price,
                   buy_fee, sell_fee, pnl, close_reason, created_at, closed_at
            FROM spot_trades
            ORDER BY id DESC LIMIT ?
        """, (limit,)).fetchall()

        return [dict(row) for row in rows]



if __name__ == "__main__":
    init_portfolio()
    print("Виртуальный SPOT-портфель готов.")
    print("Баланс:", get_wallet())
    print("Комиссия-модель:", DEFAULT_FEE_RATE * 100, "% за сторону")
