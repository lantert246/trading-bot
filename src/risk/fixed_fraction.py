from __future__ import annotations
from src.models import Signal


class FixedFractionRiskManager:
    """고정 비율 포지션 사이징"""

    def __init__(self, risk_pct: float = 0.02):
        self.risk_pct = risk_pct

    def calculate_size(self, signal: Signal, balance: float,
                       stats: dict) -> tuple[float, float]:
        if balance <= 0:
            return 0.0, 0.0
        risk_amount = balance * self.risk_pct
        distance = abs(signal.entry_price - signal.stop_loss)
        if distance == 0:
            return 0.0, self.risk_pct
        size = risk_amount / distance
        return size, self.risk_pct

    def check_daily_limit(self, daily_pnl: float) -> bool:
        return True
