from __future__ import annotations
import math
from dataclasses import dataclass, field
from src.models import Position, PositionStatus, Side


@dataclass
class BacktestMetrics:
    initial_balance: float = 0
    final_balance: float = 0
    total_return_pct: float = 0
    total_trades: int = 0
    winning_trades: int = 0
    losing_trades: int = 0
    win_rate: float = 0
    avg_win: float = 0
    avg_loss: float = 0
    avg_win_r: float = 0
    avg_loss_r: float = 0
    profit_factor: float = 0
    expectancy_r: float = 0
    max_drawdown_pct: float = 0
    max_drawdown_duration_days: int = 0
    sharpe_ratio: float = 0
    sortino_ratio: float = 0
    total_fees: float = 0
    avg_hold_time_hours: float = 0
    score_breakdown: dict = field(default_factory=dict)
    strategy_breakdown: dict = field(default_factory=dict)
    long_short_breakdown: dict = field(default_factory=dict)


def compute_metrics(
    trades: list[Position],
    equity_curve: list[tuple],
    initial_balance: float,
) -> BacktestMetrics:
    m = BacktestMetrics(initial_balance=initial_balance)

    closed = [t for t in trades if t.status == PositionStatus.CLOSED]
    m.total_trades = len(closed)

    if not closed:
        m.final_balance = initial_balance
        return m

    winners = [t for t in closed if t.pnl > 0]
    losers = [t for t in closed if t.pnl <= 0]
    m.winning_trades = len(winners)
    m.losing_trades = len(losers)
    m.win_rate = len(winners) / len(closed) if closed else 0

    if winners:
        m.avg_win = sum(t.pnl for t in winners) / len(winners)
        m.avg_win_r = sum(t.pnl_r for t in winners) / len(winners)
    if losers:
        m.avg_loss = sum(t.pnl for t in losers) / len(losers)
        m.avg_loss_r = sum(t.pnl_r for t in losers) / len(losers)

    gross_profit = sum(t.pnl for t in winners)
    gross_loss = abs(sum(t.pnl for t in losers))
    m.profit_factor = gross_profit / gross_loss if gross_loss > 0 else float('inf')

    if closed:
        m.expectancy_r = sum(t.pnl_r for t in closed) / len(closed)

    m.total_fees = sum(t.fee_paid for t in closed)

    if equity_curve:
        equities = [e[1] for e in equity_curve]
        m.final_balance = equities[-1] if equities else initial_balance
        m.total_return_pct = (m.final_balance - initial_balance) / initial_balance * 100

        peak = equities[0]
        max_dd = 0
        dd_start = 0
        max_dd_duration = 0
        current_dd_start = 0
        for i, eq in enumerate(equities):
            if eq > peak:
                peak = eq
                if current_dd_start > 0:
                    duration = i - current_dd_start
                    max_dd_duration = max(max_dd_duration, duration)
                current_dd_start = 0
            dd = (peak - eq) / peak
            if dd > max_dd:
                max_dd = dd
                if current_dd_start == 0:
                    current_dd_start = i
        m.max_drawdown_pct = max_dd * 100
        m.max_drawdown_duration_days = max_dd_duration

        if len(equities) > 1:
            returns = []
            for i in range(1, len(equities)):
                if equities[i-1] > 0:
                    returns.append((equities[i] - equities[i-1]) / equities[i-1])
            if returns:
                avg_ret = sum(returns) / len(returns)
                std_ret = (sum((r - avg_ret)**2 for r in returns) / len(returns)) ** 0.5
                m.sharpe_ratio = (avg_ret / std_ret * math.sqrt(252)) if std_ret > 0 else 0

                neg_returns = [r for r in returns if r < 0]
                if neg_returns:
                    downside_std = (sum(r**2 for r in neg_returns) / len(neg_returns)) ** 0.5
                    m.sortino_ratio = (avg_ret / downside_std * math.sqrt(252)) if downside_std > 0 else 0

    hold_times = []
    for t in closed:
        if t.open_time and t.close_time:
            dt = (t.close_time - t.open_time).total_seconds() / 3600
            hold_times.append(dt)
    if hold_times:
        m.avg_hold_time_hours = sum(hold_times) / len(hold_times)

    longs = [t for t in closed if t.side == Side.LONG]
    shorts = [t for t in closed if t.side == Side.SHORT]
    m.long_short_breakdown = {
        "long": {"count": len(longs), "win_rate": len([t for t in longs if t.pnl > 0]) / len(longs) if longs else 0, "total_pnl": sum(t.pnl for t in longs)},
        "short": {"count": len(shorts), "win_rate": len([t for t in shorts if t.pnl > 0]) / len(shorts) if shorts else 0, "total_pnl": sum(t.pnl for t in shorts)},
    }

    return m
