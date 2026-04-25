from __future__ import annotations
import pandas as pd


def validate_ohlcv(df: pd.DataFrame) -> list[str]:
    """OHLCV DataFrame의 무결성 검증. 문제 목록을 반환."""
    issues = []

    if df.empty:
        issues.append("EMPTY_DATAFRAME")
        return issues

    if df["timestamp"].duplicated().any():
        count = df["timestamp"].duplicated().sum()
        issues.append(f"DUPLICATE_TIMESTAMPS: {count}")

    if (df["high"] < df["low"]).any():
        count = (df["high"] < df["low"]).sum()
        issues.append(f"INVALID_OHLC_HIGH_LT_LOW: {count}")

    if (df["high"] < df["open"]).any() or (df["high"] < df["close"]).any():
        issues.append("HIGH_NOT_HIGHEST")

    if (df["low"] > df["open"]).any() or (df["low"] > df["close"]).any():
        issues.append("LOW_NOT_LOWEST")

    if (df["volume"] < 0).any():
        issues.append("NEGATIVE_VOLUME")

    timestamps = df["timestamp"].sort_values()
    diffs = timestamps.diff().dropna()
    if len(diffs) > 0:
        expected = diffs.mode().iloc[0] if len(diffs.mode()) > 0 else diffs.median()
        gaps = diffs[diffs > expected * 1.5]
        if len(gaps) > 0:
            issues.append(f"MISSING_CANDLES: {len(gaps)} gaps detected")

    return issues
