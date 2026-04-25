from __future__ import annotations
from collections import defaultdict
from src.models import Candle


class CandleBuffer:
    """심볼별 봉 윈도우. look-ahead bias 방지."""

    def __init__(self, max_size: int = 500):
        self.max_size = max_size
        self._buffers: dict[str, list[Candle]] = defaultdict(list)

    def append(self, candle: Candle) -> None:
        buf = self._buffers[candle.symbol]
        buf.append(candle)
        if len(buf) > self.max_size:
            self._buffers[candle.symbol] = buf[-self.max_size:]

    def window(self, symbol: str, exclude_last: bool = True) -> list[Candle]:
        """전략 평가용 윈도우. exclude_last=True면 현재 봉 제외 (닫힌 봉만)"""
        buf = self._buffers.get(symbol, [])
        if exclude_last and len(buf) > 1:
            return list(buf[:-1])
        return list(buf)

    def latest(self, symbol: str) -> Candle | None:
        buf = self._buffers.get(symbol, [])
        return buf[-1] if buf else None

    def size(self, symbol: str) -> int:
        return len(self._buffers.get(symbol, []))
