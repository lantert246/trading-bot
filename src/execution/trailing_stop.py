from __future__ import annotations
from src.models import Candle, Position, Side


class TrailingStopManager:
    """저자의 본전 -> 25% -> 50% -> 75% 단계적 스탑"""

    STAGES = [
        (0.5, "breakeven"),
        (1.0, "lock_25"),
        (2.0, "lock_50"),
        (3.0, "lock_75"),
    ]

    def __init__(self, stages: list[tuple[float, str]] | None = None):
        if stages:
            self.STAGES = stages

    def update(self, position: Position, current_candle: Candle) -> Position:
        if position.risk_per_unit == 0:
            return position

        current_price = current_candle.close
        if position.side == Side.LONG:
            r_multiple = (current_price - position.entry_price) / position.risk_per_unit
        else:
            r_multiple = (position.entry_price - current_price) / position.risk_per_unit

        for threshold, stage_name in reversed(self.STAGES):
            if r_multiple >= threshold:
                new_stop = self._calc_stop(position, stage_name, r_multiple)
                if position.side == Side.LONG and new_stop > position.current_stop:
                    position.current_stop = new_stop
                elif position.side == Side.SHORT and new_stop < position.current_stop:
                    position.current_stop = new_stop
                break

        return position

    def _calc_stop(self, pos: Position, stage: str, r_mult: float) -> float:
        risk = pos.risk_per_unit
        if stage == "breakeven":
            return pos.entry_price
        elif stage == "lock_25":
            offset = risk * 0.25
        elif stage == "lock_50":
            offset = risk * 1.0
        elif stage == "lock_75":
            offset = risk * 2.25
        else:
            return pos.current_stop

        if pos.side == Side.LONG:
            return pos.entry_price + offset
        return pos.entry_price - offset

    def should_exit(self, position: Position, candle: Candle) -> tuple[bool, str]:
        if position.side == Side.LONG:
            if candle.low <= position.current_stop:
                return True, "trailing_stop"
        else:
            if candle.high >= position.current_stop:
                return True, "trailing_stop"
        return False, ""
