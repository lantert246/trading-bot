from __future__ import annotations
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any


class Side(str, Enum):
    LONG = "LONG"
    SHORT = "SHORT"


class EventType(str, Enum):
    EVAL = "EVAL"
    RISK_CHECK = "RISK_CHECK"
    ENTRY = "ENTRY"
    EXIT = "EXIT"
    STOP_ADJUST = "STOP_ADJUST"
    FILTER = "FILTER"
    SNAPSHOT = "SNAPSHOT"


class PositionStatus(str, Enum):
    OPEN = "OPEN"
    CLOSED = "CLOSED"


@dataclass(frozen=True)
class Candle:
    timestamp: datetime
    open: float
    high: float
    low: float
    close: float
    volume: float
    symbol: str = ""
    timeframe: str = ""


@dataclass(frozen=True)
class Signal:
    symbol: str
    side: Side
    score: int
    reasons: tuple[str, ...]
    entry_price: float
    stop_loss: float
    strategy_name: str
    timestamp: datetime | None = None


@dataclass
class Position:
    id: str
    symbol: str
    side: Side
    entry_price: float
    size: float
    stop_loss: float
    current_stop: float
    status: PositionStatus = PositionStatus.OPEN
    open_time: datetime | None = None
    close_time: datetime | None = None
    exit_price: float | None = None
    exit_reason: str = ""
    pnl: float = 0.0
    pnl_r: float = 0.0
    fee_paid: float = 0.0
    strategy_name: str = ""
    events: list[dict] = field(default_factory=list)

    @property
    def risk_per_unit(self) -> float:
        return abs(self.entry_price - self.stop_loss)

    @property
    def r_multiple(self) -> float:
        if self.exit_price is None or self.risk_per_unit == 0:
            return 0.0
        if self.side == Side.LONG:
            return (self.exit_price - self.entry_price) / self.risk_per_unit
        return (self.entry_price - self.exit_price) / self.risk_per_unit


@dataclass(frozen=True)
class OrderResult:
    position_id: str
    fill_price: float
    fee: float
    slippage: float
    success: bool = True
    error: str = ""


@dataclass(frozen=True)
class Event:
    timestamp: datetime
    type: EventType
    payload: dict[str, Any] = field(default_factory=dict)


@dataclass
class BacktestResult:
    run_id: str
    config: dict
    trades: list[Position]
    events: list[Event]
    equity_curve: list[tuple[datetime, float]]
    metrics: dict | None = None
