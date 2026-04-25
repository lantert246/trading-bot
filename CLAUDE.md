# Trading Bot

## 현재 Phase
Phase 1 - 백테스트 중심 MVP

## 아키텍처
Protocol 기반 플러그인 시스템. 모든 교체 가능 모듈은 src/ports.py의 Protocol 구현체.

## 새 전략 추가
strategies/ 에 디렉토리 만들고 @StrategyRegistry.register 데코레이터.
기존 코드 수정 없이 새 파일 추가만으로 확장.

## 핵심 원칙
- 안전 제일: Half-Kelly, 슬리피지 0.3% 준수
- OCP: 새 기능 = 새 구현체. 기존 코드 수정 최소화
- 금액 계산은 float 사용 (Decimal은 성능 이슈로 백테스트에 부적합, 실전에서 도입 검토)
- 외부 API 호출에 재시도 로직 필수
- .env로 시크릿 관리 (절대 커밋 금지)

## 기술 스택
Python 3.12, Streamlit, CCXT, ta (Technical Analysis), Plotly

## 주요 문서
- docs/phase1-backtest-mvp-design.md (상세 설계)
- docs/gemini-initial-spec.md (초기 기획)

## 실행
- 백테스트 UI: uv run streamlit run ui/app.py --server.port 8501
- 테스트: uv run pytest
- 린트: uv run ruff check src/
