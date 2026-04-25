import streamlit as st
import sys
from pathlib import Path
from datetime import datetime, date

sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from src.config import AppConfig
from src.composer import Composer
from src.analytics.metrics import compute_metrics

st.set_page_config(page_title="백테스트 실행", page_icon="📊", layout="wide")
st.title("📊 백테스트 실행")

with st.sidebar:
    st.header("⚙️ 설정")

    st.subheader("1. 기간 및 종목")
    col1, col2 = st.columns(2)
    with col1:
        start_date = st.date_input("시작일", value=date(2025, 1, 1))
    with col2:
        end_date = st.date_input("종료일", value=date(2025, 12, 31))

    symbols = st.multiselect(
        "종목",
        options=["BTC/USDT", "ETH/USDT", "SOL/USDT", "BNB/USDT", "XRP/USDT"],
        default=["BTC/USDT"],
    )

    timeframe = st.selectbox("타임프레임", options=["1h", "4h", "1d", "15m"], index=0)

    st.subheader("2. 가상 자금")
    initial_balance = st.number_input("초기 잔고 ($)", value=10000.0, step=1000.0, min_value=100.0)

    st.subheader("3. 전략")
    from src.registry import StrategyRegistry
    import importlib, pkgutil
    try:
        import strategies
        for importer, modname, ispkg in pkgutil.walk_packages(strategies.__path__, strategies.__name__ + "."):
            if modname.endswith(".strategy"):
                try:
                    importlib.import_module(modname)
                except Exception:
                    pass
    except Exception:
        pass

    available = StrategyRegistry.list_all()
    if not available:
        available = ["double_bb"]

    default_strats = ["double_bb"] if "double_bb" in available else available[:1]
    active_strategies = st.multiselect("전략 선택", options=available, default=default_strats)

    st.subheader("4. 전략 파라미터")
    min_score = st.slider("최소 진입 점수", min_value=2, max_value=7, value=4)
    bb1_period = st.number_input("BB1 기간", value=20, min_value=5, max_value=50)
    bb1_std = st.number_input("BB1 표준편차", value=2.0, min_value=0.5, max_value=4.0, step=0.1)
    bb2_period = st.number_input("BB2 기간", value=4, min_value=2, max_value=20)
    bb2_std = st.number_input("BB2 표준편차", value=4.0, min_value=1.0, max_value=8.0, step=0.5)

    st.subheader("5. 리스크")
    risk_method = st.selectbox("리스크 방식", options=["kelly", "fixed_fraction"])
    max_risk = st.slider("포지션당 최대 위험 (%)", min_value=0.5, max_value=10.0, value=2.0, step=0.5)
    fee_rate = st.number_input("수수료 (%)", value=0.075, step=0.01, format="%.3f")
    slippage = st.number_input("슬리피지 (%)", value=0.1, step=0.01, format="%.2f")

run_btn = st.button("🚀 백테스트 실행", type="primary", use_container_width=True)

if run_btn:
    if not symbols:
        st.error("종목을 최소 1개 선택해주세요.")
        st.stop()

    config = AppConfig(
        initial_balance=initial_balance,
        data={
            "symbols": symbols,
            "timeframe": timeframe,
            "start_date": start_date.isoformat(),
            "end_date": end_date.isoformat(),
        },
        strategy={
            "active_strategies": active_strategies,
            "params": {
                "double_bb": {
                    "min_score": min_score,
                    "bb1_period": bb1_period,
                    "bb1_std": bb1_std,
                    "bb2_period": bb2_period,
                    "bb2_std": bb2_std,
                },
            },
        },
        risk={
            "method": risk_method,
            "max_risk_pct": max_risk / 100,
            "fee_rate": fee_rate / 100,
        },
        exchange={"slippage_pct": slippage / 100},
    )

    run_id = f"run_{datetime.now().strftime('%Y%m%d_%H%M%S')}"

    progress_bar = st.progress(0, text="데이터 로딩 중...")
    status_text = st.empty()

    try:
        engine, feed = Composer.build_backtest(config, run_id=run_id)

        status_text.text("📥 데이터 다운로드/캐시 로딩 중...")
        feed.prepare()
        progress_bar.progress(10, text="데이터 로드 완료")

        status_text.text("🧠 백테스트 실행 중...")

        def update_progress(pct):
            progress_bar.progress(int(10 + pct * 85), text=f"백테스트 진행: {pct*100:.0f}%")

        result = engine.run(
            feed=feed,
            symbols=symbols,
            initial_balance=initial_balance,
            run_id=run_id,
            progress_callback=update_progress,
        )

        progress_bar.progress(95, text="결과 분석 중...")
        metrics = compute_metrics(result.trades, result.equity_curve, initial_balance)
        result.metrics = metrics.__dict__

        progress_bar.progress(100, text="완료!")
        status_text.empty()

        st.success(f"백테스트 완료! Run ID: {run_id}")

        st.session_state["last_result"] = result
        st.session_state["last_metrics"] = metrics
        st.session_state["last_config"] = config
        st.session_state["last_run_id"] = run_id

        st.markdown("---")
        st.subheader("📊 간략 결과")

        c1, c2, c3, c4, c5 = st.columns(5)
        c1.metric("총 수익률", f"{metrics.total_return_pct:+.1f}%")
        c2.metric("승률", f"{metrics.win_rate*100:.1f}%")
        c3.metric("손익비 (PF)", f"{metrics.profit_factor:.2f}")
        c4.metric("최대 낙폭", f"-{metrics.max_drawdown_pct:.1f}%")
        c5.metric("총 거래", f"{metrics.total_trades}")

        st.info("📈 상세 결과는 [결과 분석] 페이지에서 확인하세요.")

    except Exception as e:
        progress_bar.empty()
        status_text.empty()
        st.error(f"오류 발생: {e}")
        import traceback
        st.code(traceback.format_exc())

elif "last_metrics" in st.session_state:
    m = st.session_state["last_metrics"]
    st.subheader(f"📊 이전 결과: {st.session_state.get('last_run_id', '')}")
    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("총 수익률", f"{m.total_return_pct:+.1f}%")
    c2.metric("승률", f"{m.win_rate*100:.1f}%")
    c3.metric("손익비 (PF)", f"{m.profit_factor:.2f}")
    c4.metric("최대 낙폭", f"-{m.max_drawdown_pct:.1f}%")
    c5.metric("총 거래", f"{m.total_trades}")
