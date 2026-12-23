def calculate_levels(price, signal):
    if signal == "BUY":
        stop_loss = price * 0.98
        take_profit = price * 1.04

    elif signal == "SELL":
        stop_loss = price * 1.02
        take_profit = price * 0.96

    else:
        return None

    risk = abs(price - stop_loss)
    reward = abs(take_profit - price)

    rr = reward / risk

    return {
        "entry": price,
        "sl": stop_loss,
        "tp": take_profit,
        "rr": rr
    }