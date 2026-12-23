import os
import tempfile
from spot_portfolio import init_portfolio, buy_spot, check_position_exit, get_wallet

def run_case(high, low, expected):
    with tempfile.TemporaryDirectory() as folder:
        db = os.path.join(folder, "test.db")
        init_portfolio(1000, db_path=db)
        buy = buy_spot("BTCUSDT", 50000, budget=100,
                       stop_loss=49000, take_profit=52000, db_path=db)
        assert buy["status"] == "BOUGHT"
        result = check_position_exit(high, low, db_path=db)
        if expected is None:
            assert result is None
            assert get_wallet(db_path=db)["open_positions"] == 1
        else:
            assert result["reason"] == expected
            assert get_wallet(db_path=db)["open_positions"] == 0
        return result

if __name__ == "__main__":
    print("Тест 1 — уровни не достигнуты:", run_case(51000, 49500, None))
    print("Тест 2 — Take Profit:", run_case(52500, 50000, "TAKE_PROFIT"))
    print("Тест 3 — Stop Loss:", run_case(50500, 48500, "STOP_LOSS"))
    print("Тест 4 — SL и TP в одной свече:", run_case(52500, 48500, "STOP_LOSS"))
    print("ВСЕ ТЕСТЫ SL/TP ПРОЙДЕНЫ.")
