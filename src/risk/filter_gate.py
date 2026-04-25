from __future__ import annotations
from datetime import datetime


class FilterGate:
    """일일 손실/이익 한도 체크"""

    def __init__(self, daily_loss_limit_pct: float = 0.03,
                 daily_profit_target_pct: float = 0.05):
        self.daily_loss_limit_pct = daily_loss_limit_pct
        self.daily_profit_target_pct = daily_profit_target_pct

    def can_trade(self, now: datetime, daily_pnl: float,
                  balance: float) -> tuple[bool, str]:
        if balance <= 0:
            return False, "zero_balance"

        if daily_pnl <= -(balance * self.daily_loss_limit_pct):
            return False, "daily_loss_limit"

        if daily_pnl >= balance * self.daily_profit_target_pct:
            return False, "daily_target_reached"

        return True, "OK"
