# 프로젝트명: AI-Powered Binance Auto-Trading System (Agile MVP)

## 1. 프로젝트 개요
* **목표:** 맥미니(Mac Mini) 환경에서 도커(Docker)를 활용하여 샌드박스화된 AI 자동매매 시스템 구축.
* **핵심 철학:** 애자일(Agile) 방식으로 단계별 MVP 구현. 1차 목표는 '승인 후 매매'를 통한 리스크 관리.
* **주요 기술 스택:** Python, Docker, Binance API (CCXT), Telegram Bot API, OpenClaw (AI Agent).

---

## 2. 시스템 아키텍처 및 환경
* **인프라:** 맥미니 기반 Docker Container 환경.
* **샌드박스:** OpenClaw 내 AI 에이전트 활용.
* **데이터 소스:** Binance API (WebSocket/REST) 및 TradingView Webhook.
* **상태 관리:** 컨테이너 재시작 시 상태 유지를 위한 Persistence Layer (Redis 또는 SQLite) 설계.

---

## 3. 매매 전략: 더블 볼린저 밴드 (Double B)
유튜버 김직선의 '더블비' 전략을 기반으로 하향 돌파하거나 20이평선 이탈 시 매도.

---

## 4. 리스크 관리 모듈 (핵심 과제)
1.  **켈리 공식 (Kelly Criterion):**
    * 수식: f* = (bp - q) / b (보수적 운용을 위해 Half-Kelly 적용).
    * 과거 승률(p)과 손익비(b)를 실시간 데이터베이스에서 가져와 투입 비중 결정.
2.  **슬리피지(Slippage) 관리:**
    * 시장가 주문 전 Binance Order Book(호가창) 분석.
    * 예상 체결 단가와 현재가의 오차 계산. 설정 임계값(예: 0.3%) 초과 시 주문 차단 및 알림.

---

## 5. 단계별 개발 로드맵
### [Phase 1] 텔레그램 승인형 MVP (현재 단계)
* **기능:** 신호 포착 → 켈리/슬리피지 계산 → 텔레그램 승인 요청 → 사용자 [승인] 클릭 시 매매 실행.
* **UI:** 텔레그램 Inline Keyboard (승인/거절 버튼).

### [Phase 2] 전용 대시보드 및 복합 조건 설정
* **기능:** 전용 앱 구축, AND/OR 조건 필터 GUI 설정, 포지션 모니터링.

### [Phase 3] 백테스팅 가이드
* **수수료 반영:** 바이낸스 현물/선물 수수료(0.075%~0.1%) 반드시 포함.
* **슬리피지 페널티:** 백테스팅 시 체결가에 강제로 0.1% 이상의 슬리피지 페널티를 부여하여 보수적으로 검증.
* **성능 지표:** 승률(Win Rate), 손익비(Profit Factor), 최대 낙폭(MDD)을 중심으로 켈리 비중 조정.
