from __future__ import annotations
from src.models import Signal


class KellyRiskManager:
    """Half-Kelly 포지션 사이징"""

    def __init__(self, max_risk_pct: float = 0.02, min_samples: int = 30,
                 daily_loss_limit_pct: float = 0.03):
        self.max_risk_pct = max_risk_pct
        self.min_samples = min_samples
        self.daily_loss_limit_pct = daily_loss_limit_pct

    def calculate_size(self, signal: Signal, balance: float,
                       stats: dict) -> tuple[float, float]:
        if balance <= 0:
            return 0.0, 0.0

        sample_size = stats.get("sample_size", 0)
        if sample_size < self.min_samples:
            risk_pct = min(0.005, self.max_risk_pct)
        else:
            p = stats.get("win_rate", 0.5)
            avg_win = stats.get("avg_win", 1.0)
            avg_loss = abs(stats.get("avg_loss", 1.0))
            if avg_loss == 0:
                avg_loss = 1.0
            b = avg_win / avg_loss

            kelly = (b * p - (1 - p)) / b if b > 0 else 0
            kelly = max(0, min(kelly, 0.25))
            risk_pct = kelly * 0.5

        risk_pct = max(0.005, min(risk_pct, self.max_risk_pct))

        risk_amount = balance * risk_pct
        distance = abs(signal.entry_price - signal.stop_loss)
        if distance == 0:
            return 0.0, risk_pct

        size = risk_amount / distance
        return size, risk_pct

    def check_daily_limit(self, daily_pnl: float) -> bool:
        return True
