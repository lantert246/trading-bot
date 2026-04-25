import streamlit as st
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

st.set_page_config(
    page_title="Trading Bot Dashboard",
    page_icon="📊",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.title("Trading Bot Dashboard")
st.markdown("---")

col1, col2, col3 = st.columns(3)
with col1:
    st.markdown("### 📊 백테스트")
    st.markdown("전략 파라미터를 설정하고 과거 데이터로 검증")
    st.page_link("pages/1_backtest.py", label="백테스트 실행", icon="🚀")

with col2:
    st.markdown("### 📈 결과 분석")
    st.markdown("백테스트 결과를 상세 분석")
    st.page_link("pages/2_results.py", label="결과 보기", icon="📈")

with col3:
    st.markdown("### ⚙️ 정보")
    st.markdown("시스템 상태 및 설정")

st.markdown("---")
st.caption("Trading Bot v0.1.0 | Phase 1: 백테스트 MVP")
