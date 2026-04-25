import streamlit as st
import sys
from pathlib import Path
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent.parent.parent))

st.set_page_config(page_title="결과 분석", page_icon="📈", layout="wide")
st.title("📈 백테스트 결과 분석")

if "last_result" not in st.session_state or "last_metrics" not in st.session_state:
    st.warning("백테스트를 먼저 실행해주세요.")
    st.page_link("pages/1_backtest.py", label="백테스트 실행하기", icon="📊")
    st.stop()

result = st.session_state["last_result"]
metrics = st.session_state["last_metrics"]
run_id = st.session_state.get("last_run_id", "N/A")

st.caption(f"Run ID: {run_id}")

from ui.components.kpi_cards import render_kpi_cards
render_kpi_cards(metrics)

st.markdown("---")

from ui.components.chart import create_equity_curve, create_pnl_distribution, create_cumulative_pnl

tab1, tab2, tab3, tab4 = st.tabs(["📈 자산 곡선", "📊 손익 분석", "📋 거래 로그", "🔍 분해 분석"])

with tab1:
    equity_fig = create_equity_curve(result.equity_curve, metrics.initial_balance)
    st.plotly_chart(equity_fig, use_container_width=True, key="equity_curve")

with tab2:
    col1, col2 = st.columns(2)
    with col1:
        dist_fig = create_pnl_distribution(result.trades)
        st.plotly_chart(dist_fig, use_container_width=True, key="pnl_dist")
    with col2:
        cum_fig = create_cumulative_pnl(result.trades)
        st.plotly_chart(cum_fig, use_container_width=True, key="cum_pnl")

with tab3:
    if result.trades:
        trade_data = []
        for t in sorted(result.trades, key=lambda x: x.open_time or x.close_time, reverse=True):
            trade_data.append({
                "시간": t.open_time.strftime("%Y-%m-%d %H:%M") if t.open_time else "N/A",
                "종목": t.symbol,
                "방향": t.side.value,
                "진입가": f"${t.entry_price:,.2f}",
                "청산가": f"${t.exit_price:,.2f}" if t.exit_price else "N/A",
                "수량": f"{t.size:.6f}",
                "PnL": f"${t.pnl:+,.2f}",
                "R배수": f"{t.pnl_r:+.2f}",
                "사유": t.exit_reason,
                "전략": t.strategy_name,
            })
        df = pd.DataFrame(trade_data)
        st.dataframe(df, use_container_width=True, height=500)

        csv = df.to_csv(index=False).encode("utf-8")
        st.download_button("📥 CSV 다운로드", csv, f"trades_{run_id}.csv", "text/csv")
    else:
        st.info("거래 내역이 없습니다.")

with tab4:
    st.subheader("롱/숏 분석")
    ls = metrics.long_short_breakdown
    col1, col2 = st.columns(2)
    with col1:
        st.markdown("**LONG**")
        if ls.get("long"):
            st.metric("거래 수", ls["long"]["count"])
            st.metric("승률", f"{ls['long']['win_rate']*100:.1f}%")
            st.metric("총 PnL", f"${ls['long']['total_pnl']:+,.2f}")
    with col2:
        st.markdown("**SHORT**")
        if ls.get("short"):
            st.metric("거래 수", ls["short"]["count"])
            st.metric("승률", f"{ls['short']['win_rate']*100:.1f}%")
            st.metric("총 PnL", f"${ls['short']['total_pnl']:+,.2f}")

    if result.trades:
        st.subheader("종목별 분석")
        by_symbol = {}
        for t in result.trades:
            if t.symbol not in by_symbol:
                by_symbol[t.symbol] = {"trades": 0, "wins": 0, "pnl": 0}
            by_symbol[t.symbol]["trades"] += 1
            if t.pnl > 0:
                by_symbol[t.symbol]["wins"] += 1
            by_symbol[t.symbol]["pnl"] += t.pnl

        sym_data = []
        for sym, data in by_symbol.items():
            sym_data.append({
                "종목": sym,
                "거래 수": data["trades"],
                "승률": f"{data['wins']/data['trades']*100:.1f}%",
                "총 PnL": f"${data['pnl']:+,.2f}",
            })
        st.dataframe(pd.DataFrame(sym_data), use_container_width=True)
