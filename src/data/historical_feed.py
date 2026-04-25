from __future__ import annotations
import time
from datetime import datetime
from pathlib import Path
from typing import Iterator

import ccxt
import pandas as pd

from src.models import Candle


class HistoricalFeed:
    """Binance OHLCV -> Parquet 캐시 -> Candle Stream"""

    def __init__(self, symbols: list[str], timeframe: str = "1h",
                 start_date: str = "2025-01-01", end_date: str = "2025-12-31",
                 cache_dir: str = "data/cache"):
        self.symbols = symbols
        self.timeframe = timeframe
        self.start_date = start_date
        self.end_date = end_date
        self.cache_dir = Path(cache_dir)
        self.exchange = ccxt.binance({"enableRateLimit": True})
        self._data: dict[str, pd.DataFrame] = {}

    def _cache_path(self, symbol: str) -> Path:
        safe = symbol.replace("/", "_")
        path = self.cache_dir / safe
        path.mkdir(parents=True, exist_ok=True)
        return path / f"{self.timeframe}.parquet"

    def _load_cache(self, symbol: str) -> pd.DataFrame | None:
        p = self._cache_path(symbol)
        if p.exists():
            return pd.read_parquet(p)
        return None

    def _save_cache(self, symbol: str, df: pd.DataFrame) -> None:
        df.to_parquet(self._cache_path(symbol), index=False)

    def fetch_range(self, symbol: str) -> pd.DataFrame:
        cached = self._load_cache(symbol)
        start_ms = int(datetime.fromisoformat(self.start_date).timestamp() * 1000)
        end_ms = int(datetime.fromisoformat(self.end_date).timestamp() * 1000)

        if cached is not None and len(cached) > 0:
            cached_start = cached["timestamp"].min()
            cached_end = cached["timestamp"].max()
            if cached_start <= start_ms and cached_end >= end_ms:
                mask = (cached["timestamp"] >= start_ms) & (cached["timestamp"] <= end_ms)
                return cached[mask].reset_index(drop=True)

        all_ohlcv = []
        since = start_ms
        while since < end_ms:
            ohlcv = self.exchange.fetch_ohlcv(symbol, self.timeframe, since=since, limit=1000)
            if not ohlcv:
                break
            all_ohlcv.extend(ohlcv)
            since = ohlcv[-1][0] + 1
            time.sleep(self.exchange.rateLimit / 1000)

        if not all_ohlcv:
            return pd.DataFrame(columns=["timestamp", "open", "high", "low", "close", "volume"])

        df = pd.DataFrame(all_ohlcv, columns=["timestamp", "open", "high", "low", "close", "volume"])
        df = df.drop_duplicates(subset=["timestamp"]).sort_values("timestamp").reset_index(drop=True)

        if cached is not None and len(cached) > 0:
            df = pd.concat([cached, df]).drop_duplicates(subset=["timestamp"]).sort_values("timestamp").reset_index(drop=True)

        self._save_cache(symbol, df)

        mask = (df["timestamp"] >= start_ms) & (df["timestamp"] <= end_ms)
        return df[mask].reset_index(drop=True)

    def prepare(self) -> None:
        """모든 심볼의 데이터를 미리 로드/다운로드"""
        for symbol in self.symbols:
            self._data[symbol] = self.fetch_range(symbol)

    def stream(self, symbol: str, timeframe: str = "") -> Iterator[Candle]:
        if symbol not in self._data:
            self._data[symbol] = self.fetch_range(symbol)
        df = self._data[symbol]
        for _, row in df.iterrows():
            yield Candle(
                timestamp=datetime.utcfromtimestamp(row["timestamp"] / 1000),
                open=row["open"],
                high=row["high"],
                low=row["low"],
                close=row["close"],
                volume=row["volume"],
                symbol=symbol,
                timeframe=self.timeframe,
            )

    def available_symbols(self) -> list[str]:
        return list(self.symbols)
