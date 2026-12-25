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
