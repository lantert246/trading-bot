import plotly.graph_objects as go
from plotly.subplots import make_subplots
from datetime import datetime


def create_equity_curve(equity_curve: list[tuple[datetime, float]],
                        initial_balance: float) -> go.Figure:
    if not equity_curve:
        return go.Figure()

    times = [e[0] for e in equity_curve]
    values = [e[1] for e in equity_curve]

    fig = go.Figure()
    fig.add_trace(go.Scatter(
        x=times, y=values, mode="lines",
        name="Equity", line=dict(color="#2196F3", width=2),
        fill="tozeroy", fillcolor="rgba(33,150,243,0.1)",
    ))

    fig.add_hline(y=initial_balance, line_dash="dash",
                  line_color="gray", annotation_text="초기 잔고")

    peak = initial_balance
    dd_x, dd_y = [], []
    for t, v in zip(times, values):
        if v > peak:
            peak = v
        dd_x.append(t)
        dd_y.append(v - peak)

    fig.add_trace(go.Scatter(
        x=dd_x, y=[initial_balance + d for d in dd_y],
        mode="lines", name="Drawdown",
        line=dict(color="rgba(244,67,54,0.3)", width=1),
        fill="tonexty", fillcolor="rgba(244,67,54,0.1)",
        visible="legendonly",
    ))

    fig.update_layout(
        title="자산 곡선 (Equity Curve)",
        xaxis_title="시간",
        yaxis_title="자산 ($)",
        hovermode="x unified",
        height=450,
        template="plotly_white",
    )
    return fig


def create_pnl_distribution(trades) -> go.Figure:
    if not trades:
        return go.Figure()

    pnls = [t.pnl for t in trades]

    fig = go.Figure()
    fig.add_trace(go.Histogram(
        x=pnls, nbinsx=30, name="PnL 분포",
        marker_color=["#4CAF50" if p > 0 else "#F44336" for p in pnls],
    ))

    colors = ["#4CAF50" if p > 0 else "#F44336" for p in pnls]
    fig.add_trace(go.Histogram(
        x=[p for p in pnls if p > 0], name="이익", marker_color="#4CAF50", opacity=0.7,
    ))
    fig.add_trace(go.Histogram(
        x=[p for p in pnls if p <= 0], name="손실", marker_color="#F44336", opacity=0.7,
    ))

    fig.update_layout(
        title="손익 분포",
        xaxis_title="PnL ($)",
        yaxis_title="거래 수",
        barmode="overlay",
        height=350,
        template="plotly_white",
    )
    return fig


def create_cumulative_pnl(trades) -> go.Figure:
    if not trades:
        return go.Figure()

    sorted_trades = sorted(trades, key=lambda t: t.close_time or t.open_time)
    cum_pnl = []
    running = 0
    times = []
    for t in sorted_trades:
        running += t.pnl
        cum_pnl.append(running)
        times.append(t.close_time or t.open_time)

    fig = go.Figure()
    fig.add_trace(go.Scatter(
        x=times, y=cum_pnl, mode="lines+markers",
        name="누적 PnL",
        line=dict(color="#2196F3", width=2),
        marker=dict(
            size=6,
            color=["#4CAF50" if p > 0 else "#F44336"
                   for p in [t.pnl for t in sorted_trades]],
        ),
    ))

    fig.add_hline(y=0, line_dash="dash", line_color="gray")

    fig.update_layout(
        title="누적 손익",
        xaxis_title="시간",
        yaxis_title="누적 PnL ($)",
        height=350,
        template="plotly_white",
    )
    return fig
