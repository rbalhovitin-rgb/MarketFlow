from exchange import Exchange
from indicators import add_ema, add_rsi
from strategy import analyze_market

exchange = Exchange()

symbols = [
    "BTCUSDT",
    "ETHUSDT",
    "SOLUSDT",
    "XRPUSDT",
    "BNBUSDT"
]

results = []

for symbol in symbols:

    df = exchange.get_candles(symbol)

    df = add_ema(df)
    df = add_rsi(df)

    score, reasons = analyze_market(df)

    results.append((symbol, score))

results.sort(key=lambda x: x[1], reverse=True)

print("=" * 45)
print("РЕЙТИНГ МОНЕТ")
print("=" * 45)

for symbol, score in results:
    print(f"{symbol:10}  {score}/100")