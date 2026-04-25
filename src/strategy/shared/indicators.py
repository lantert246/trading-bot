from __future__ import annotations
import pandas as pd
import ta


def add_bollinger_bands(df: pd.DataFrame, period: int = 20, std: float = 2.0,
                        prefix: str = "bb") -> pd.DataFrame:
    """볼린저 밴드 추가"""
    indicator = ta.volatility.BollingerBands(df["close"], window=period, window_dev=std)
    df[f"{prefix}_upper"] = indicator.bollinger_hband()
    df[f"{prefix}_middle"] = indicator.bollinger_mavg()
    df[f"{prefix}_lower"] = indicator.bollinger_lband()
    return df


def add_ma(df: pd.DataFrame, period: int = 20, col: str = "close") -> pd.DataFrame:
    """이동평균선 추가"""
    df[f"ma{period}"] = df[col].rolling(window=period).mean()
    return df


def add_rsi(df: pd.DataFrame, period: int = 14) -> pd.DataFrame:
    """RSI 추가"""
    df["rsi"] = ta.momentum.RSIIndicator(df["close"], window=period).rsi()
    return df


def is_ma_uptrending(ma_series: pd.Series, lookback: int = 5) -> bool:
    """MA가 최근 lookback 봉 동안 우상향인지"""
    if len(ma_series) < lookback:
        return False
    recent = ma_series.iloc[-lookback:]
    if recent.isna().any():
        return False
    return all(recent.iloc[i] <= recent.iloc[i + 1] for i in range(len(recent) - 1))


def is_ma_downtrending(ma_series: pd.Series, lookback: int = 5) -> bool:
    """MA가 최근 lookback 봉 동안 우하향인지"""
    if len(ma_series) < lookback:
        return False
    recent = ma_series.iloc[-lookback:]
    if recent.isna().any():
        return False
    return all(recent.iloc[i] >= recent.iloc[i + 1] for i in range(len(recent) - 1))


def detect_rsi_bullish_divergence(df: pd.DataFrame, lookback: int = 14) -> bool:
    """RSI 강세 다이버전스 감지: 가격 저점 하락 + RSI 저점 상승"""
    if len(df) < lookback * 2:
        return False
    recent = df.iloc[-lookback * 2:]
    mid = len(recent) // 2
    first_half = recent.iloc[:mid]
    second_half = recent.iloc[mid:]

    price_lower = second_half["low"].min() < first_half["low"].min()
    rsi_higher = second_half["rsi"].min() > first_half["rsi"].min()

    return price_lower and rsi_higher
