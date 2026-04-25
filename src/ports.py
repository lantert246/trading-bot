"""
시스템의 모든 교체 가능 모듈 인터페이스 정의.
모든 구현체는 이 Protocol만 준수하면 엔진에 플러그인 가능.
"""
from __future__ import annotations
from typing import Protocol, Iterator, runtime_checkable
from src.models import Candle, Signal, Position, OrderResult, Event


@runtime_checkable
class DataFeed(Protocol):
    """Historical / Live / CSV 등 교체 가능"""
    def stream(self, symbol: str, timeframe: str) -> Iterator[Candle]: ...
    def available_symbols(self) -> list[str]: ...


@runtime_checkable
class Strategy(Protocol):
    """더블비 / RSI역추세 / ML 등 교체/병행 가능"""
    @property
    def name(self) -> str: ...
    def evaluate(self, symbol: str, candles: list[Candle]) -> Signal | None: ...
    def required_warmup(self) -> int: ...
    def configure(self, params: dict) -> None: ...


@runtime_checkable
class RiskManager(Protocol):
    """Kelly / FixedFraction / 커스텀 교체 가능"""
    def calculate_size(
        self, signal: Signal, balance: float, stats: dict
    ) -> tuple[float, float]: ...
    def check_daily_limit(self, daily_pnl: float) -> bool: ...


@runtime_checkable
class Exchange(Protocol):
    """Fake(시뮬) / Binance(실전) 교체 가능"""
    def open_position(
        self, symbol: str, side: str, size: float, entry_price: float,
        stop_loss: float
    ) -> OrderResult: ...
    def close_position(self, position_id: str, exit_price: float) -> OrderResult: ...
    def modify_stop(self, position_id: str, new_stop: float) -> None: ...
    def get_open_positions(self) -> list[Position]: ...


@runtime_checkable
class StopManager(Protocol):
    """Trailing / ATR / Fixed 교체 가능"""
    def update(self, position: Position, current_candle: Candle) -> Position: ...
    def should_exit(
        self, position: Position, candle: Candle
    ) -> tuple[bool, str]: ...


@runtime_checkable
class EventSink(Protocol):
    """File / DB / WebSocket Push 교체 가능"""
    def emit(self, event: Event) -> None: ...
    def flush(self) -> None: ...
