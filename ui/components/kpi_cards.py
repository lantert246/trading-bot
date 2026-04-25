import streamlit as st


def render_kpi_cards(metrics):
    c1, c2, c3, c4, c5 = st.columns(5)

    color_return = "normal" if metrics.total_return_pct >= 0 else "inverse"
    c1.metric("총 수익률", f"{metrics.total_return_pct:+.1f}%",
              delta=f"${metrics.final_balance - metrics.initial_balance:+,.0f}",
              delta_color=color_return)

    c2.metric("승률", f"{metrics.win_rate * 100:.1f}%",
              delta=f"{metrics.winning_trades}W / {metrics.losing_trades}L")

    pf_text = f"{metrics.profit_factor:.2f}" if metrics.profit_factor < 100 else "∞"
    c3.metric("손익비 (PF)", pf_text)

    c4.metric("최대 낙폭", f"-{metrics.max_drawdown_pct:.1f}%")

    c5.metric("총 거래", f"{metrics.total_trades}",
              delta=f"수수료: ${metrics.total_fees:.0f}")

    st.markdown("---")

    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("Sharpe Ratio", f"{metrics.sharpe_ratio:.2f}")
    c2.metric("Sortino Ratio", f"{metrics.sortino_ratio:.2f}")
    c3.metric("기대값 (R)", f"{metrics.expectancy_r:+.3f}")
    c4.metric("평균 이익", f"${metrics.avg_win:+.1f}")
    c5.metric("평균 손실", f"${metrics.avg_loss:+.1f}")
