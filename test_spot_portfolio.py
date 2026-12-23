import os
import tempfile

from spot_portfolio import (
    init_portfolio,
    get_wallet,
    buy_spot,
    sell_open_position,
    get_trade_history
)


def main():
    with tempfile.TemporaryDirectory() as folder:
        db_path = os.path.join(folder, "test_spot.db")

        init_portfolio(1000, db_path=db_path)
        print("1. Стартовый кошелёк:", get_wallet(db_path=db_path))

        purchase = buy_spot(
            "BTCUSDT", price=50000, budget=100,
            fee_rate=0.001, db_path=db_path
        )
        print("2. Тестовая покупка:", purchase)

        duplicate = buy_spot(
            "BTCUSDT", price=50000, budget=100,
            fee_rate=0.001, db_path=db_path
        )
        print("3. Повторная покупка (должна быть пропущена):", duplicate)

        sale = sell_open_position(
            price=51000, reason="TEST_TP",
            fee_rate=0.001, db_path=db_path
        )
        print("4. Тестовая продажа:", sale)

        print("5. Итоговый кошелёк:", get_wallet(db_path=db_path))
        print("6. История:", get_trade_history(db_path=db_path))

        assert purchase["status"] == "BOUGHT"
        assert duplicate["status"] == "SKIPPED"
        assert sale["status"] == "SOLD"
        assert get_wallet(db_path=db_path)["open_positions"] == 0
        print("\nТЕСТ ПРОЙДЕН: покупка, защита от дубля и продажа работают.")


if __name__ == "__main__":
    main()
