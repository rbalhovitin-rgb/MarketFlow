
import os
import httpx
from dotenv import load_dotenv

load_dotenv()

token = os.getenv("BOT_TOKEN")

if not token:
    print("ОШИБКА: BOT_TOKEN не найден в .env")
else:
    try:
        response = httpx.get(
            f"https://api.telegram.org/bot{token}/getMe",
            timeout=20
        )

        print("HTTP статус:", response.status_code)

        data = response.json()

        if data.get("ok"):
            print("БОТ УСПЕШНО ПОДКЛЮЧЕН!")
            print("Имя:", data["result"]["first_name"])
            print("Username:", data["result"]["username"])
        else:
            print("ОШИБКА TELEGRAM:", data)

    except Exception as e:
        print("ОШИБКА СОЕДИНЕНИЯ:", e)
