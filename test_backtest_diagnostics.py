import backtest_diagnostics as diagnostics


def test_usd1_is_excluded():
    assert diagnostics.is_suitable_symbol("USD1USDT") is False


def test_known_stablecoins_are_excluded():
    for symbol in ("USDTUSDT", "USDCUSDT", "DAIUSDT", "FDUSDUSDT"):
        assert diagnostics.is_suitable_symbol(symbol) is False


def test_regular_spot_symbols_are_allowed():
    for symbol in ("BTCUSDT", "ETHUSDT", "PUMPUSDT"):
        assert diagnostics.is_suitable_symbol(symbol) is True


def test_leveraged_tokens_are_excluded():
    for symbol in ("BTC2LUSDT", "ETH3SUSDT", "XRPBULLUSDT"):
        assert diagnostics.is_suitable_symbol(symbol) is False


def test_non_usdt_pairs_are_excluded():
    assert diagnostics.is_suitable_symbol("BTCEUR") is False


def test_summary_calculates_average_win_and_loss():
    trades = [
        {"return_pct": 2.0, "reason": "TP"},
        {"return_pct": -1.0, "reason": "SL"},
        {"return_pct": -0.5, "reason": "TIME"},
    ]
    result = diagnostics.summarize(trades)

    assert result["n"] == 3
    assert result["avg_win"] == 2.0
    assert result["avg_loss"] == -0.75
    assert result["sl"] == 1
    assert result["tp"] == 1
    assert result["time"] == 1

def test_simulate_one_exit_time_is_candle_close():
    import pandas as pd

    df = pd.DataFrame({
        "time": [0, diagnostics.HOUR_MS, 2 * diagnostics.HOUR_MS],
        "open": [100.0, 101.0, 102.0],
        "high": [101.0, 102.0, 103.0],
        "low": [99.0, 100.0, 101.0],
        "close": [100.0, 101.0, 102.0],
        "RSI": [55.0, 56.0, 57.0],
        "ADX14": [25.0, 25.0, 25.0],
        "ATR_PCT": [1.0, 1.0, 1.0],
        "VOL_RATIO": [1.0, 1.0, 1.0],
        "EMA_GAP_PCT": [0.5, 0.5, 0.5],
    })

    trade = diagnostics.simulate_one(df, 0, 1)

    assert trade is not None
    assert trade["entry_time"] == diagnostics.HOUR_MS
    assert trade["exit_time"] == 2 * diagnostics.HOUR_MS


def test_run_period_allows_next_entry_after_previous_candle_closes(monkeypatch):
    import pandas as pd

    df = pd.DataFrame({
        "time": [
            0,
            diagnostics.HOUR_MS,
            2 * diagnostics.HOUR_MS,
            3 * diagnostics.HOUR_MS,
        ]
    })

    calls = []

    def fake_simulate_one(frame, signal_i, horizon):
        calls.append(signal_i)
        exit_i = signal_i + 1
        return {
            "entry_time": int(frame.iloc[exit_i]["time"]),
            "exit_time": int(frame.iloc[exit_i]["time"]) + diagnostics.HOUR_MS,
            "return_pct": 0.1,
        }

    monkeypatch.setattr(diagnostics, "simulate_one", fake_simulate_one)

    trades, signal_count = diagnostics.run_period(
        df, [0, 1, 2], 0, len(df), 1
    )

    assert signal_count == 3
    assert calls == [0, 1, 2]
    assert len(trades) == 3