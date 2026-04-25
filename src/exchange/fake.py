from __future__ import annotations
import uuid
from datetime import datetime
from src.models import Position, OrderResult, Side, PositionStatus


class FakeExchange:
    """시뮬레이션 거래소. 수수료 + 슬리피지 페널티 적용."""

    def __init__(self, fee_rate: float = 0.00075, slippage_pct: float = 0.001):
        self.fee_rate = fee_rate
        self.slippage_pct = slippage_pct
        self._positions: dict[str, Position] = {}

    def open_position(self, symbol: str, side: str, size: float,
                      entry_price: float, stop_loss: float,
                      timestamp: datetime | None = None,
                      strategy_name: str = "") -> OrderResult:
        slip = entry_price * self.slippage_pct
        if side == Side.LONG or side == "LONG":
            fill_price = entry_price + slip
        else:
            fill_price = entry_price - slip

        fee = fill_price * size * self.fee_rate
        pos_id = f"p_{uuid.uuid4().hex[:8]}"

        position = Position(
            id=pos_id,
            symbol=symbol,
            side=Side(side) if isinstance(side, str) else side,
            entry_price=fill_price,
            size=size,
            stop_loss=stop_loss,
            current_stop=stop_loss,
            open_time=timestamp,
            fee_paid=fee,
            strategy_name=strategy_name,
        )
        self._positions[pos_id] = position

        return OrderResult(
            position_id=pos_id,
            fill_price=fill_price,
            fee=fee,
            slippage=abs(fill_price - entry_price),
        )

    def close_position(self, position_id: str, exit_price: float,
                       reason: str = "", timestamp: datetime | None = None) -> OrderResult:
        pos = self._positions.get(position_id)
        if not pos:
            return OrderResult(position_id=position_id, fill_price=0, fee=0,
                              slippage=0, success=False, error="Position not found")

        slip = exit_price * self.slippage_pct
        if pos.side == Side.LONG:
            fill_price = exit_price - slip
        else:
            fill_price = exit_price + slip

        fee = fill_price * pos.size * self.fee_rate
        pos.exit_price = fill_price
        pos.close_time = timestamp
        pos.exit_reason = reason
        pos.status = PositionStatus.CLOSED
        pos.fee_paid += fee

        if pos.side == Side.LONG:
            pos.pnl = (fill_price - pos.entry_price) * pos.size - pos.fee_paid
        else:
            pos.pnl = (pos.entry_price - fill_price) * pos.size - pos.fee_paid

        if pos.risk_per_unit > 0:
            pos.pnl_r = pos.r_multiple

        return OrderResult(
            position_id=position_id,
            fill_price=fill_price,
            fee=fee,
            slippage=abs(fill_price - exit_price),
        )

    def modify_stop(self, position_id: str, new_stop: float) -> None:
        if position_id in self._positions:
            self._positions[position_id].current_stop = new_stop

    def get_open_positions(self) -> list[Position]:
        return [p for p in self._positions.values() if p.status == PositionStatus.OPEN]

    def get_all_positions(self) -> list[Position]:
        return list(self._positions.values())

    def get_closed_positions(self) -> list[Position]:
        return [p for p in self._positions.values() if p.status == PositionStatus.CLOSED]
