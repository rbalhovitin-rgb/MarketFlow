from ta.trend import EMAIndicator


def add_ema(df):

    ema20 = EMAIndicator(
        close=df["close"],
        window=20
    )

    ema50 = EMAIndicator(
        close=df["close"],
        window=50
    )

    df["EMA20"] = ema20.ema_indicator()
    df["EMA50"] = ema50.ema_indicator()

    return df
from ta.momentum import RSIIndicator


def add_rsi(df):

    rsi = RSIIndicator(
        close=df["close"],
        window=14
    )

    df["RSI"] = rsi.rsi()

    return df
def get_trend(df):

    last = df.iloc[-1]

    if last["EMA20"] > last["EMA50"]:
        return "📈 ВОСХОДЯЩИЙ ТРЕНД"

    elif last["EMA20"] < last["EMA50"]:
        return "📉 НИСХОДЯЩИЙ ТРЕНД"

    else:
        return "➡️ БОКОВИК"