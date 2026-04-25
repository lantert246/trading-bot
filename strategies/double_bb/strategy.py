from __future__ import annotations
import pandas as pd
from src.models import Candle, Signal, Side
from src.registry import StrategyRegistry
from src.strategy.shared.indicators import (
    add_bollinger_bands, add_ma, add_rsi,
    is_ma_uptrending, is_ma_downtrending, detect_rsi_bullish_divergence,
)


def _candles_to_df(candles: list[Candle]) -> pd.DataFrame:
    data = [{
        "timestamp": c.timestamp, "open": c.open, "high": c.high,
        "low": c.low, "close": c.close, "volume": c.volume,
    } for c in candles]
    return pd.DataFrame(data)


def _detect_candle_pattern(row: pd.Series, prev_row: pd.Series | None = None) -> str | None:
    body = abs(row["close"] - row["open"])
    total = row["high"] - row["low"]
    if total == 0:
        return None
    body_ratio = body / total

    upper_wick = row["high"] - max(row["close"], row["open"])
    lower_wick = min(row["close"], row["open"]) - row["low"]

    if lower_wick > body * 2 and upper_wick < body * 0.5 and row["close"] >= row["open"]:
        return "hammer"
    if body_ratio < 0.1 and total > 0:
        return "doji"
    if body_ratio > 0.7 and row["close"] > row["open"]:
        return "marubozu_bull"
    if body_ratio > 0.7 and row["close"] < row["open"]:
        return "marubozu_bear"
    return None


@StrategyRegistry.register("double_bb")
class DoubleBBStrategy:
    """더캔이지추격깨 전략 — 7개 근거 점수제"""

    name = "double_bb"

    def __init__(self, params: dict | None = None):
        p = params or {}
        self.bb1_period = p.get("bb1_period", 20)
        self.bb1_std = p.get("bb1_std", 2.0)
        self.bb2_period = p.get("bb2_period", 4)
        self.bb2_std = p.get("bb2_std", 4.0)
        self.ma_period = p.get("ma_period", 20)
        self.ma_lookback = p.get("ma_lookback", 5)
        self.min_score = p.get("min_score", 4)
        self.support_lookback = p.get("support_lookback", 50)
        self.support_tolerance = p.get("support_tolerance", 0.005)

    def required_warmup(self) -> int:
        return max(self.bb1_period, self.bb2_period, self.ma_period) + 10

    def configure(self, params: dict) -> None:
        self.__init__(params)

    def evaluate(self, symbol: str, candles: list[Candle]) -> Signal | None:
        if len(candles) < self.required_warmup():
            return None

        df = _candles_to_df(candles)
        df = add_bollinger_bands(df, self.bb1_period, self.bb1_std, prefix="bb1")
        df = add_bollinger_bands(df, self.bb2_period, self.bb2_std, prefix="bb2")
        df = add_ma(df, self.ma_period)
        df = add_rsi(df)

        last = df.iloc[-1]
        prev = df.iloc[-2] if len(df) > 1 else None

        long_signal = self._evaluate_long(df, last, prev, symbol, candles[-1])
        if long_signal:
            return long_signal

        short_signal = self._evaluate_short(df, last, prev, symbol, candles[-1])
        return short_signal

    def _evaluate_long(self, df, last, prev, symbol, candle) -> Signal | None:
        score = 0
        reasons = []

        bb1_lower = last.get("bb1_lower")
        bb2_lower = last.get("bb2_lower")
        if pd.isna(bb1_lower) or pd.isna(bb2_lower):
            return None

        if last["low"] <= bb1_lower and last["low"] <= bb2_lower:
            score += 2
            reasons.append("DoubleBB_lower")
        elif last["low"] <= bb1_lower:
            score += 1
            reasons.append("BB1_lower")
        else:
            return None

        pattern = _detect_candle_pattern(last, prev)
        if pattern in ("hammer", "doji", "marubozu_bull"):
            score += 1
            reasons.append(f"candle:{pattern}")

        ma_col = f"ma{self.ma_period}"
        if ma_col in df.columns and not df[ma_col].isna().all():
            if is_ma_uptrending(df[ma_col], self.ma_lookback):
                score += 1
                reasons.append("MA20_up")

        support = self._find_support(df)
        if support and abs(last["close"] - support) / support < self.support_tolerance:
            score += 1
            reasons.append("at_support")

        if "rsi" in df.columns and not df["rsi"].isna().all():
            if detect_rsi_bullish_divergence(df):
                score += 1
                reasons.append("RSI_div")

        day_low = df.iloc[-min(24, len(df)):]["low"].min()
        if last["low"] <= day_low:
            score += 1
            reasons.append("day_low_touch")

        if score < self.min_score:
            return Signal(
                symbol=symbol, side=Side.LONG, score=score,
                reasons=tuple(reasons), entry_price=last["close"],
                stop_loss=last["low"] * 0.998, strategy_name=self.name,
                timestamp=candle.timestamp,
            )

        stop_loss = min(last["low"], bb1_lower) * 0.998 if bb1_lower else last["low"] * 0.998

        return Signal(
            symbol=symbol, side=Side.LONG, score=score,
            reasons=tuple(reasons), entry_price=last["close"],
            stop_loss=stop_loss, strategy_name=self.name,
            timestamp=candle.timestamp,
        )

    def _evaluate_short(self, df, last, prev, symbol, candle) -> Signal | None:
        score = 0
        reasons = []

        bb1_upper = last.get("bb1_upper")
        bb2_upper = last.get("bb2_upper")
        if pd.isna(bb1_upper) or pd.isna(bb2_upper):
            return None

        if last["high"] >= bb1_upper and last["high"] >= bb2_upper:
            score += 2
            reasons.append("DoubleBB_upper")
        elif last["high"] >= bb1_upper:
            score += 1
            reasons.append("BB1_upper")
        else:
            return None

        pattern = _detect_candle_pattern(last, prev)
        if pattern in ("doji", "marubozu_bear"):
            score += 1
            reasons.append(f"candle:{pattern}")

        ma_col = f"ma{self.ma_period}"
        if ma_col in df.columns and not df[ma_col].isna().all():
            if is_ma_downtrending(df[ma_col], self.ma_lookback):
                score += 1
                reasons.append("MA20_down")

        resistance = self._find_resistance(df)
        if resistance and abs(last["close"] - resistance) / resistance < self.support_tolerance:
            score += 1
            reasons.append("at_resistance")

        if "rsi" in df.columns and not df["rsi"].isna().all():
            rsi_val = last.get("rsi")
            if not pd.isna(rsi_val) and rsi_val > 70:
                score += 1
                reasons.append("RSI_overbought")

        day_high = df.iloc[-min(24, len(df)):]["high"].max()
        if last["high"] >= day_high:
            score += 1
            reasons.append("day_high_touch")

        stop_loss = max(last["high"], bb1_upper) * 1.002 if bb1_upper else last["high"] * 1.002

        return Signal(
            symbol=symbol, side=Side.SHORT, score=score,
            reasons=tuple(reasons), entry_price=last["close"],
            stop_loss=stop_loss, strategy_name=self.name,
            timestamp=candle.timestamp,
        )

    def _find_support(self, df: pd.DataFrame) -> float | None:
        lookback = min(self.support_lookback, len(df))
        if lookback < 5:
            return None
        recent = df.iloc[-lookback:]
        return recent["low"].min()

    def _find_resistance(self, df: pd.DataFrame) -> float | None:
        lookback = min(self.support_lookback, len(df))
        if lookback < 5:
            return None
        recent = df.iloc[-lookback:]
        return recent["high"].max()
