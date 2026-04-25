# Phase 1: 백테스트 중심 MVP — 시스템 설계 문서

> **상태**: 설계 v2 (2026-04-25)
> **이전 문서**: [`gemini-initial-spec.md`](./gemini-initial-spec.md) — 초기 텔레그램 승인형 MVP 기획
> **이 문서**: 백테스트 우선 MVP로 방향 전환 후의 통합 설계

---

## 0. 설계 철학

### 0.1 핵심 컨셉

| 구분 | 기존 (v1, gemini-initial-spec) | 새 설계 (v2, 본 문서) |
|------|-------------------------------|----------------------|
| **돈** | 실제 자금 (소액) | **가상 자금 (사용자 입력)** |
| **주문** | Binance 실주문 + 텔레그램 승인 | **시뮬레이션 (Fake Exchange)** |
| **모드** | 라이브만 | **2개 모드 동일 엔진** |
| **UI** | 텔레그램 | **웹 대시보드 (Streamlit)** |
| **목표** | 수익 | **알고리즘 검증 + 시각적 분석** |

### 0.2 설계 원칙

| 원칙 | 구현 방향 |
|------|----------|
| **저자 룰 = 진입 후보 발굴기** | "확률 높은 자리"는 점수화해서 N점 이상만 후보 |
| **자동매매 ≠ 자동주문** | Phase 1은 **신호만 자동, 주문은 시뮬레이션** |
| **손절 우선** | 진입 신호보다 손절가가 먼저 결정되어야 신호 생성 |
| **각 장 독립** | Asia/EU/US는 별도 컨텍스트 (저자: "기회는 3번") |
| **백테스트 == 라이브** | 같은 엔진, 데이터 소스만 다름 → 코드 일관성 |

---

## 1. 듀얼 모드 아키텍처

**같은 엔진, 다른 데이터 소스** — 가장 핵심적인 설계 포인트.

```mermaid
flowchart TD
    UI["🖥️ Streamlit Web Dashboard<br/>설정 · 백테스트 · 결과 분석 · 라이브 페이퍼 · 튜닝"]

    UI --> HR["📜 HistoricalRunner<br/>(과거 기간 재생)"]
    UI --> LR["🔴 LivePaperRunner<br/>(실시간 페이퍼)"]

    HR --> HF["💾 HistoricalDataFeed<br/>Parquet 캐시"]
    LR --> LF["📡 LiveWebSocketFeed<br/>Binance / CFD"]

    HF --> CS["🕯️ Candle Stream (통일 인터페이스)"]
    LF --> CS

    CS --> ENG

    subgraph ENG ["🧠 BacktestEngine (이벤트 루프)"]
        IND["📊 IndicatorEngine"] --> SIG["🎯 SignalDetector<br/>(더캔이지추격깨)"]
        SIG --> RM["⚖️ RiskManager<br/>Kelly · 슬립 · 한도"]
        RM --> FE["💸 FakeExchange<br/>+ StopManager"]
        FE --> EL["📝 EventLogger"]
    end

    EL --> STORE
    subgraph STORE ["💾 Persistent Store"]
        T["runs/{run_id}/trades.parquet"]
        E["runs/{run_id}/events.jsonl"]
        EQ["runs/{run_id}/equity.parquet"]
        CFG["runs/{run_id}/config.yaml"]
    end

    STORE --> UI
```

**중요한 설계 결정:**

- `HistoricalRunner`와 `LivePaperRunner`는 **데이터 소스만 다르고**, 그 뒤 엔진은 100% 동일
- → 백테스트에서 검증된 코드가 그대로 페이퍼 트레이딩, 나중에 실거래에서도 동작
- → 백테스트와 실전의 결과 차이 = **데이터 차이뿐**

---

## 2. 데이터 레이어

### 2.1 데이터 흐름

```mermaid
flowchart LR
    EX["🌐 거래소 API<br/>(Binance / Dukascopy)"] -->|REST/WS| FETCH["fetch_range()"]
    FETCH --> GAP{"캐시 갭<br/>존재?"}
    GAP -->|Yes| DL["📥 누락 구간만<br/>다운로드"]
    GAP -->|No| LOAD["📂 캐시 로드"]
    DL --> MERGE["병합 + 중복 제거"]
    MERGE --> SAVE["💾 Parquet 저장"]
    SAVE --> VAL["✅ 무결성 검증"]
    LOAD --> VAL
    VAL --> STREAM["⏱️ 시간 순서 yield"]
    STREAM --> ENG["BacktestEngine"]
```

### 2.2 과거 데이터 캐시 전략

```python
class HistoricalDataFeed:
    """
    Binance/CCXT에서 OHLCV를 받아 Parquet으로 캐시.
    재실행 시 디스크에서 즉시 로드 (수십 GB도 빠름).
    """

    CACHE_DIR = "data/cache/{symbol}/{timeframe}.parquet"

    async def fetch_range(self, symbol, tf, start, end):
        cached = self.load_cached(symbol, tf)
        missing = self.find_gaps(cached, start, end)

        for gap_start, gap_end in missing:
            new_data = await self.fetch_from_exchange(
                symbol, tf, gap_start, gap_end,
                rate_limit=True
            )
            cached = pd.concat([cached, new_data]).drop_duplicates()

        self.save_cached(symbol, tf, cached)
        return cached.loc[start:end]

    def stream(self, symbol, tf, start, end):
        """봉을 시간 순서대로 yield (실시간 시뮬레이션)"""
        df = self.load_range(symbol, tf, start, end)
        for ts, row in df.iterrows():
            yield Candle(timestamp=ts, **row.to_dict())
```

### 2.3 데이터 무결성 체크

```python
def validate_data(df):
    issues = []
    if df.index.has_duplicates:
        issues.append("DUPLICATE_TIMESTAMPS")

    expected_freq = "1H"
    gaps = pd.date_range(df.index.min(), df.index.max(), freq=expected_freq)
    missing = set(gaps) - set(df.index)
    if missing:
        issues.append(f"MISSING_CANDLES: {len(missing)}")

    if (df['high'] < df['low']).any():
        issues.append("INVALID_OHLC")

    return issues
```

UI에 **데이터 품질 표시기**를 두어, 백테스트 실행 전 사용자가 신뢰할 만한 데이터인지 확인 가능.

---

## 3. 매매 알고리즘 (Signal Detector)

### 3.1 신호 평가 흐름

```mermaid
flowchart TD
    START["🕯️ 새 봉 수신"] --> BB["BB(20,2) 하단 터치?"]
    BB -->|No| SKIP["❌ 평가 종료<br/>(트리거 없음)"]
    BB -->|Yes| BB2["BB(4,4) 하단 동시 터치?"]
    BB2 -->|Yes| S2["score += 2<br/>'DoubleBB_lower'"]
    BB2 -->|No| S1["score += 1<br/>'BB1_lower'"]

    S2 --> CAND
    S1 --> CAND

    CAND["🕯️ 캔들 패턴<br/>(망치/도지/장대양봉)"] --> MA["📈 20MA 우상향<br/>(5봉 lookback)"]
    MA --> SUP["🧱 매물대 근접<br/>(±0.3%)"]
    SUP --> TL["📐 추세선 지지<br/>(2회 이상 터치)"]
    TL --> RSI["📊 RSI 다이버전스"]
    RSI --> LV["🔑 핵심 레벨 돌파<br/>(당일 저가 등)"]
    LV --> SCORE{"점수 ≥<br/>임계값?"}

    SCORE -->|No| REJECT["❌ 거절 로깅<br/>(EVAL/REJECTED)"]
    SCORE -->|Yes| MTF["🌐 멀티 TF 정렬 검증<br/>(1w / 1d / 4h)"]
    MTF -->|미정렬| REJECT
    MTF -->|정렬| ACCEPT["✅ 신호 후보 확정<br/>(EVAL/ACCEPTED)"]

    ACCEPT --> RM["⚖️ RiskManager로 전달"]
```

### 3.2 "더캔이지추격깨" → 점수 함수

저자의 7개 근거를 **독립 함수**로 분리하고, 각 봉마다 **가중치 합**을 계산합니다.

```python
def evaluate_long_signal(symbol, tf="1h"):
    candle = get_latest_candle(symbol, tf)
    bb1 = calc_bollinger(symbol, tf, 20, 2)
    bb2 = calc_bollinger(symbol, tf, 4, 4)

    score = 0
    reasons = []

    # 1. 더블비 (필수 트리거)
    if touches_lower_band(candle, bb1) and touches_lower_band(candle, bb2):
        score += 2; reasons.append("DoubleBB_lower")
    elif touches_lower_band(candle, bb1):
        score += 1; reasons.append("BB1_lower")
    else:
        return None  # 더블비 없으면 진입 후보 자체가 아님

    # 2. 캔들 패턴
    pattern = detect_candle_pattern(candle)
    if pattern in ["hammer", "bullish_doji", "marubozu_bull"]:
        score += 1; reasons.append(f"candle:{pattern}")

    # 3. 이평선 우상향
    ma20 = calc_ma(symbol, tf, 20)
    if is_uptrending(ma20, lookback=5):
        score += 1; reasons.append("MA20_up")

    # 4. 지지선/매물대
    support = find_volume_profile_support(symbol, tf, lookback=200)
    if abs(candle.close - support) / support < 0.003:
        score += 1; reasons.append("at_support")

    # 5. 추세선
    trendline = fit_uptrend_line(symbol, tf, min_touches=2)
    if trendline and is_near(candle.low, trendline.value_at(candle.time), 0.002):
        score += 1; reasons.append("trendline")

    # 6. 이격도 (저점 갱신 후 다이버전스)
    if rsi_bullish_divergence(symbol, tf):
        score += 1; reasons.append("RSI_div")

    # 7. 시가/저가/고가 위치
    if breaks_key_level(candle, levels=["day_low", "prev_day_low"]):
        score += 1; reasons.append("level_break")

    if score >= MIN_ENTRY_SCORE:
        return {
            "side": "LONG",
            "score": score,
            "reasons": reasons,
            "entry_zone": (candle.close * 0.998, candle.close * 1.002),
            "stop_loss": calc_stop_loss(candle, support, bb1),
            "targets": calc_target_zones(symbol, tf)
        }
    return None
```

**핵심 포인트:**

- **더블비를 필수 게이트**로 (저자: "BB에 닿는 순간이 변동성 시작")
- **각 근거는 독립 함수** → 단위 테스트 가능, 백테스트 시 가중치 튜닝 가능
- **점수 임계값(MIN_ENTRY_SCORE)** 은 백테스트로 최적화

### 3.3 멀티 타임프레임 정렬

저자: "추세선이 다른 시간 프레임에도 작동하는지"

```python
def is_multi_tf_aligned(symbol, side="LONG"):
    weekly_trend = get_trend(symbol, "1w")
    daily_trend = get_trend(symbol, "1d")
    h4_trend = get_trend(symbol, "4h")

    if side == "LONG":
        return weekly_trend != "DOWN" and daily_trend != "DOWN"
    # 저자: 롱:숏 = 7:3 → 숏은 더 엄격하게
    return weekly_trend == "DOWN" and daily_trend == "DOWN" and h4_trend == "DOWN"
```

---

## 4. 필터 게이트 (거래 금지 조건)

```mermaid
flowchart TD
    NOW["⏰ 현재 시각"] --> CAL{"📅 경제 지표<br/>발표 ±30분?"}
    CAL -->|FOMC| BLOCK1["🚫 차단<br/>blocked_by_FOMC"]
    CAL -->|NFP| BLOCK2["🚫 차단<br/>blocked_by_NFP"]
    CAL -->|CPI| BLOCK3["🚫 차단<br/>blocked_by_CPI"]
    CAL -->|JOBLESS| BLOCK4["🚫 차단"]
    CAL -->|CRUDE| BLOCK5["🚫 차단"]
    CAL -->|None| OPT{"옵션 만기 주?"}

    OPT -->|Yes| BLOCK6["🚫 차단<br/>options_expiry"]
    OPT -->|No| LOSS{"일일 손실<br/>한도 도달?"}

    LOSS -->|Yes| BLOCK7["🚫 차단<br/>daily_loss_limit"]
    LOSS -->|No| TGT{"일일 익절<br/>목표 달성?"}

    TGT -->|Yes| BLOCK8["🚫 차단<br/>daily_target_reached"]
    TGT -->|No| OK["✅ 거래 허용"]
```

```python
def should_skip_trading(now: datetime, symbol: str) -> tuple[bool, str]:
    today_events = economic_calendar.events_today()

    blockers = ["FOMC", "NFP", "CPI", "JOBLESS_CLAIMS", "CRUDE_INVENTORY"]
    for event in today_events:
        if event.type in blockers and event.impact == "HIGH":
            if abs((now - event.time).total_seconds()) < 1800:
                return True, f"blocked_by_{event.type}"

    if is_options_expiry_week(now):
        return True, "options_expiry"

    daily_pnl = position_tracker.get_daily_pnl()
    if daily_pnl <= -DAILY_LOSS_LIMIT:
        return True, "daily_loss_limit"

    if daily_pnl >= DAILY_PROFIT_TARGET:
        return True, "daily_target_reached"

    return False, "OK"
```

---

## 5. 리스크 매니저 (포지션 사이저)

### 5.1 Half-Kelly + 절대 한도

```python
def calculate_position_size(symbol, signal, account_balance):
    # 1. 통계 가져오기 (최근 100거래)
    stats = trade_journal.get_stats(symbol, last_n=100)
    if stats.sample_size < 30:
        risk_pct = 0.005  # 표본 부족 → 최소 비중
    else:
        p = stats.win_rate
        b = stats.avg_win / abs(stats.avg_loss)
        kelly = (b * p - (1 - p)) / b
        kelly = max(0, min(kelly, 0.25))
        risk_pct = kelly * 0.5  # Half-Kelly

    # 2. 저자 절대 한도 (예수금 1~10%)
    risk_pct = max(0.01, min(risk_pct, 0.10))

    # 3. 손절가까지의 거리로 수량 역산
    risk_amount = account_balance * risk_pct
    distance = abs(signal.entry - signal.stop_loss)
    contracts = risk_amount / (distance * symbol.point_value)

    # 4. 합산 노출 한도 (저자: 종목별 포인트 합)
    if would_exceed_total_exposure(symbol, contracts):
        contracts = adjust_for_total_exposure(symbol, contracts)

    return contracts, risk_pct
```

### 5.2 슬리피지 가드

```python
def estimate_slippage(symbol, side, contracts):
    orderbook = exchange.fetch_order_book(symbol, limit=20)
    levels = orderbook['asks'] if side == "LONG" else orderbook['bids']

    remaining = contracts
    weighted_price = 0
    for price, qty in levels:
        fill = min(remaining, qty)
        weighted_price += price * fill
        remaining -= fill
        if remaining <= 0:
            break

    if remaining > 0:
        return None, "INSUFFICIENT_LIQUIDITY"

    avg_fill = weighted_price / contracts
    mid = (orderbook['asks'][0][0] + orderbook['bids'][0][0]) / 2
    slippage_pct = abs(avg_fill - mid) / mid

    if slippage_pct > SLIPPAGE_THRESHOLD:  # 0.3%
        return None, f"SLIPPAGE_TOO_HIGH:{slippage_pct:.4f}"

    return avg_fill, "OK"
```

### 5.3 백테스트에서의 슬리피지 시뮬

호가창이 없는 과거 데이터에서는 **고정 페널티** + **변동성 비례 페널티** 조합:

```python
def simulated_slippage(candle, signal, base_pct=0.001):
    volatility_factor = (candle.high - candle.low) / candle.close
    extra = min(volatility_factor * 0.5, 0.005)
    total = base_pct + extra
    return total
```

---

## 6. 백테스트 엔진 (이벤트 드리븐)

### 6.1 메인 시퀀스

```mermaid
sequenceDiagram
    participant U as 사용자
    participant UI as Streamlit UI
    participant R as HistoricalRunner
    participant F as DataFeed
    participant E as BacktestEngine
    participant S as SignalDetector
    participant RM as RiskManager
    participant FE as FakeExchange
    participant L as EventLogger

    U->>UI: 백테스트 설정 + 실행
    UI->>R: run(config)
    R->>F: fetch_range(symbols, start, end)
    F-->>R: validated candles
    R->>E: initialize(config)
    loop 각 봉마다
        F-->>E: yield candle
        E->>E: update_open_positions(candle)
        E->>S: evaluate(symbol, window)
        S-->>L: log_evaluation
        alt 신호 있음 + 점수 통과
            S-->>E: signal
            E->>RM: calculate_size + check_slippage
            RM-->>L: log_risk_check
            alt 리스크 OK
                E->>FE: open_position(signal, size)
                FE-->>L: log_entry
            else 리스크 차단
                FE--xL: log_rejection
            end
        end
        E->>L: snapshot(equity)
    end
    E->>L: finalize()
    L->>UI: results
    UI->>U: 대시보드 표시
```

### 6.2 핵심 루프

```python
class BacktestEngine:
    def __init__(self, config: BacktestConfig):
        self.config = config
        self.portfolio = SimPortfolio(initial_balance=config.initial_balance)
        self.fake_exchange = FakeExchange(config)
        self.signal_detector = SignalDetector(config.strategy_params)
        self.risk_manager = RiskManager(config.risk_params)
        self.stop_manager = StopManager(config.stop_params)
        self.logger = EventLogger(config.run_id)
        self.candle_buffer = CandleBuffer(max_size=500)

    def run(self, data_feed):
        for candle in data_feed.stream():
            self.candle_buffer.append(candle)

            self._update_open_positions(candle)

            if not self._can_trade(candle.timestamp):
                continue

            for symbol in self.config.symbols:
                if self.portfolio.has_open_position(symbol):
                    continue

                signal = self.signal_detector.evaluate(
                    symbol, self.candle_buffer.window(symbol)
                )

                self.logger.log_evaluation(candle.timestamp, symbol, signal)

                if signal and signal.score >= self._threshold(candle.timestamp):
                    self._handle_signal(signal, candle)

            self.portfolio.snapshot(candle.timestamp)

        return self.logger.finalize()
```

### 6.3 시뮬레이션 정확도 (Look-ahead Bias 방지)

```python
class CandleBuffer:
    """
    핵심: 신호 평가 시점에는 '현재 봉이 닫혔다'고 가정.
    다음 봉의 시가로만 진입 (현실적 슬리피지 페널티 추가).
    """

    def window(self, symbol):
        return self.buffer[symbol][:-1]  # 직전 닫힌 봉까지만

    def latest_closed(self, symbol):
        return self.buffer[symbol][-1]


def _handle_signal(self, signal, current_candle):
    next_candle_open = self._peek_next_open(current_candle)

    fill_price = next_candle_open * (
        1 + 0.001 if signal.side == "LONG" else 1 - 0.001
    )

    fee = fill_price * size * 0.00075  # 선물 수수료

    position = self.fake_exchange.open(
        symbol=signal.symbol,
        side=signal.side,
        size=signal.size,
        entry_price=fill_price,
        stop_loss=signal.stop_loss,
        fee=fee,
    )

    self.logger.log_entry(position, signal, fill_price, fee)
```

---

## 7. 트레일링 스탑 매니저

저자의 "본전 → 25% → 50% → 75% 단계적 스탑" 구현.

### 7.1 단계 다이어그램

```mermaid
flowchart LR
    E["📍 진입<br/>(stop = 손절가)"] -->|0.5R 도달| BE["🟡 본전 스탑<br/>(stop = entry)"]
    BE -->|1.0R| L25["🟢 25% 보존<br/>(stop = entry + 0.25R)"]
    L25 -->|2.0R| L50["🟢 50% 보존<br/>(stop = entry + 1.0R)"]
    L50 -->|3.0R| L75["🟢 75% 보존<br/>(stop = entry + 2.25R)"]

    E -.->|반대 신호 출현| FX["🚪 강제 청산"]
    BE -.->|매물대 이탈| FX
    L25 -.->|1시간 룰 위반| FX
    L50 -.->|반대 신호| FX
    L75 -.->|반대 신호| FX
```

### 7.2 구현

```python
class TrailingStopManager:
    STAGES = [
        # (이익률 도달, 스탑 위치)
        (0.5,  "breakeven"),     # 0.5R 익절 → 본전
        (1.0,  "lock_25%"),      # 1R → 25% 보존
        (2.0,  "lock_50%"),      # 2R → 50% 보존
        (3.0,  "lock_75%"),      # 3R → 75% 보존
    ]

    async def monitor(self, position):
        async for tick in price_stream(position.symbol):
            r_multiple = (tick - position.entry) / position.risk_per_unit

            for threshold, stop_type in reversed(self.STAGES):
                if r_multiple >= threshold:
                    new_stop = self.calc_stop(position, stop_type)
                    if new_stop != position.current_stop:
                        await exchange.modify_stop(position.id, new_stop)
                        await event_logger.log_stop_adjust(position, new_stop)
                    break

            # 청산 조건: 매물대 완전 이탈 / 반대 신호 / 1시간 룰
            if self.should_force_exit(position, tick):
                await exchange.close_position(position.id)
                await event_logger.log_exit(position, reason=self.exit_reason)
                break
```

---

## 8. 장(세션) 컨텍스트 매니저

### 8.1 세션 타임라인 (KST 기준)

```mermaid
gantt
    title 글로벌 장 운영 시간 (KST 기준)
    dateFormat HH:mm
    axisFormat %H:%M

    section Asia
    한국/일본/홍콩          :asia, 08:00, 17:00

    section Europe
    런던 (서머타임 포함)    :eu, 17:00, 02:00

    section US (변동성 ↑)
    뉴욕 + EU 겹침 (2h)     :crit, overlap, 23:30, 02:00
    뉴욕 단독                :us, 02:00, 06:00

    section CME
    시카고 선물 (24h-)     :done, cme, 08:00, 30:00
```

### 8.2 구현

```python
class SessionContext:
    def current_session(self, now: datetime):
        kst_hour = (now.astimezone(KST)).hour
        if 8 <= kst_hour < 17:
            return "ASIA"
        elif 17 <= kst_hour < 23 or kst_hour < 1.5:
            return "EU"
        else:
            return "US"

    def is_overlap_zone(self, now):
        # US 시작 후 2시간 = 변동성 폭발 (저자 강조)
        kst_hour = now.astimezone(KST).hour
        return 23 <= kst_hour or kst_hour < 1

    def session_signal_threshold(self, session):
        # 장별 진입 임계값 차등 (저자: 미장은 원웨이 위험)
        return {
            "ASIA": 4,     # 되돌림 약함 → 보통 임계값
            "EU":   4,
            "US":   5,     # 더 엄격하게
        }[session]
```

---

## 9. 이벤트 로깅 (분석의 핵심)

**모든 의사결정**을 추적 가능하게 — "왜 진입 안 했지?"에 답할 수 있어야 합니다.

### 9.1 이벤트 스키마

```jsonl
{"ts":"2025-03-15T08:00:00","type":"EVAL","symbol":"BTC","score":3,"reasons":["BB1_lower","Hammer","MA20_up"],"decision":"REJECTED","reason":"score_below_threshold(4)"}
{"ts":"2025-03-15T09:00:00","type":"EVAL","symbol":"BTC","score":5,"reasons":["DoubleBB_lower","Hammer","MA20_up","Support","TrendLine"],"decision":"ACCEPTED"}
{"ts":"2025-03-15T09:00:00","type":"RISK_CHECK","symbol":"BTC","kelly":0.04,"size":0.15,"risk_pct":0.023,"slippage":0.0012,"verdict":"OK"}
{"ts":"2025-03-15T10:00:00","type":"ENTRY","position_id":"p_001","symbol":"BTC","side":"LONG","entry":67250,"stop":66500,"size":0.15,"fee":7.56}
{"ts":"2025-03-15T11:00:00","type":"STOP_ADJUST","position_id":"p_001","old_stop":66500,"new_stop":67250,"trigger":"breakeven_at_0.5R"}
{"ts":"2025-03-15T13:00:00","type":"EXIT","position_id":"p_001","exit":68200,"reason":"trailing_stop","pnl":142.5,"pnl_r":1.27,"hold_time":"3h"}
{"ts":"2025-03-15T13:00:00","type":"FILTER","reason":"FOMC_announcement_in_30min","blocked_until":"2025-03-15T15:30:00"}
```

### 9.2 이벤트 타입

| 타입 | 의미 | 분석 용도 |
|------|------|---------|
| `EVAL` | 신호 평가 (점수, 근거) | 어떤 조건에서 신호가 나오는지 |
| `RISK_CHECK` | 리스크 검증 | 슬리피지/Kelly로 차단된 케이스 |
| `ENTRY` | 진입 체결 | 실제 거래 분석 |
| `STOP_ADJUST` | 트레일링 스탑 조정 | 스탑 전략 효과 측정 |
| `EXIT` | 청산 | PnL 분석 |
| `FILTER` | 거래 차단 | 필터 정책 영향도 |
| `SNAPSHOT` | 매 봉 자산 상태 | Equity curve, MDD |

이 로그가 있으면 **"왜?"에 모두 답할 수 있습니다.**

---

## 10. 결과 분석 지표

### 10.1 성과 지표 (자동 계산)

```python
@dataclass
class BacktestMetrics:
    initial_balance: float
    final_balance: float
    total_return_pct: float
    annualized_return: float

    total_trades: int
    win_rate: float
    avg_win_r: float
    avg_loss_r: float
    profit_factor: float
    expectancy_r: float

    max_drawdown_pct: float
    max_drawdown_duration_days: int
    sharpe_ratio: float
    sortino_ratio: float
    calmar_ratio: float

    total_signals_evaluated: int
    signals_accepted: int
    signals_rejected_by_score: int
    signals_rejected_by_risk: int
    signals_blocked_by_filter: int

    score_breakdown: dict           # 점수별 EV
    session_breakdown: dict         # 장별 성과
    symbol_breakdown: dict          # 종목별 성과
    reason_contribution: dict       # 각 근거의 기여도
```

### 10.2 핵심 인사이트 (사용자에게 보여줄 것)

- **점수 5점 이상의 EV가 4점보다 2배 높다** → 임계값을 5로 올려야
- **EU 세션의 승률이 65%, US 세션은 48%** → US 세션 임계값 강화 필요
- **나스닥 PF 2.1, 골드 PF 0.8** → 골드는 전략 미적합
- **`TrendLine` 근거가 있을 때 승률이 +12%** → 가중치 상승

---

## 11. UI 설계 (Streamlit)

### 11.1 페이지 구조

```mermaid
mindmap
  root((🏠 Trading Bot<br/>Dashboard))
    📊 백테스트 실행
      1단계: 데이터 다운로드/캐시
      2단계: 전략 파라미터
      3단계: 리스크 설정
      4단계: 실행 진행률
    📈 결과 분석
      Overview KPI + Equity
      Trade Inspector
      Filter Analysis
      Comparison
    🔴 라이브 페이퍼
      실시간 차트
      모의 포지션
      이벤트 피드
    ⚙️ 파라미터 튜닝
      Grid Search
      Walk-Forward
    📁 저장된 런 목록
```

### 11.2 백테스트 실행 화면 (목업)

```
═══════════════════════════════════════════════════════════════
📊 새 백테스트 실행
═══════════════════════════════════════════════════════════════

┌─ 1️⃣ 기간 및 종목 ──────────────────────────────────────────┐
│  시작일: [2025-01-01 ▼]  종료일: [2025-12-31 ▼]            │
│  타임프레임: [1h ▼]                                         │
│  종목: ☑ NASDAQ ☑ GOLD ☐ OIL ☑ EURUSD ☐ GBPUSD            │
│  📦 데이터 상태: ✅ 캐시됨 (8,760개 봉, 결측 없음)            │
└─────────────────────────────────────────────────────────────┘

┌─ 2️⃣ 가상 자금 ─────────────────────────────────────────────┐
│  초기 잔고: [$ 10,000  ]                                    │
│  통화: [USD ▼]                                              │
│  복리: ☑ 활성화 (저자 권장)                                  │
└─────────────────────────────────────────────────────────────┘

┌─ 3️⃣ 전략 파라미터 ─────────────────────────────────────────┐
│  최소 진입 점수: [4 ━━━●━━━ 7]                              │
│  BB1: 기간 [20] / 표준편차 [2.0]                            │
│  BB2: 기간 [4]  / 표준편차 [4.0]                            │
│  MA20 우상향 lookback: [5]                                  │
│  ▼ 고급 설정                                                │
└─────────────────────────────────────────────────────────────┘

┌─ 4️⃣ 리스크 ────────────────────────────────────────────────┐
│  Kelly 모드: [Half-Kelly ▼]                                 │
│  포지션당 최대 위험: [● 1%  ○ 2%  ○ 5%  ○ 10%]             │
│  일일 손실 한도: [-3%]                                      │
│  슬리피지 임계값: [0.3%]                                    │
│  진입 슬리피지 페널티: [0.1%]                                │
│  수수료: [0.075%]                                           │
└─────────────────────────────────────────────────────────────┘

┌─ 5️⃣ 필터 ─────────────────────────────────────────────────┐
│  ☑ FOMC 회피  ☑ NFP 회피  ☑ CPI 회피  ☑ 옵션만기 회피      │
│  ☐ 주말 갭 회피                                              │
└─────────────────────────────────────────────────────────────┘

         [ 🚀 백테스트 실행 ]   [ 💾 설정 저장 ]
```

### 11.3 결과 화면 (목업)

```
═══════════════════════════════════════════════════════════════
📈 백테스트 결과: run_20260425_2148
═══════════════════════════════════════════════════════════════

┌─ KPI 카드 ─────────────────────────────────────────────────┐
│ 총 수익률    승률      손익비      MDD       총 거래       │
│ +47.3%      58.2%     2.14       -8.7%     142          │
│ ▲ 양호       ✅ 좋음    ✅ 우수    ✅ 안전    ──         │
└────────────────────────────────────────────────────────────┘

┌─ 자산 곡선 ─────────────────────────────────────────────────┐
│  $14,730 ╭───────────────────────────────────╮              │
│          │                            ╱╲╱╲   │ Equity      │
│          │                  ╱╲    ╱╲╱╯       │              │
│  $10,000 │──────────╱╲────╱╯ ╲──╱╯           │              │
│          │       ╱╲╱  ╲──╱                   │              │
│          │   ╱╲╱╯                            │              │
│  $9,130  ╰───────────────────────────────────╯              │
│           Jan  Mar  May  Jul  Sep  Nov  Dec                  │
│                                                              │
│  MDD 영역 음영 처리 / 거래 진입 점 마커 표시                   │
└──────────────────────────────────────────────────────────────┘

┌─ 점수별 분석 ─────────────────────────────────────────────────┐
│  점수    거래수    승률     평균R     PF                       │
│  4점      48      52%     +0.31    1.4                        │
│  5점      62      61%     +0.55    2.1   ← Sweet Spot         │
│  6점      24      71%     +0.89    3.2                        │
│  7점       8      88%     +1.42    8.5                        │
│                                                                │
│  💡 인사이트: 5점 이상으로 진입 시 PF 2.1 → 임계값 상향 추천   │
└────────────────────────────────────────────────────────────────┘

┌─ 세션별 분석 ─────────────────────────────────────────────────┐
│  세션      거래   승률   평균R    누적PnL                      │
│  ASIA      45     53%   +0.21   +$420                          │
│  EU        67     65%   +0.62   +$2,890   ← 핵심 시간대        │
│  US        30     43%   -0.15   -$590    ← 손실               │
│                                                                │
│  💡 US 세션 임계값을 +1점 강화하면 -$590 → 추정 -$120          │
└────────────────────────────────────────────────────────────────┘

┌─ 거래 로그 (필터/정렬 가능) ──────────────────────────────────┐
│ 시간              종목  방향  점수  진입    청산    PnL    이유 │
│ 2025-03-15 09:00 BTC  LONG  5    67250   68200   +$143  TS   │
│ 2025-03-15 14:00 GLD  LONG  4    2150    2180    +$60   TGT  │
│ 2025-03-16 02:00 BTC  SHORT 6    68100   67200   +$135  TS   │
│ ...                                                            │
│ [↓ 클릭 시 상세 차트 + 모든 이벤트 로그 표시]                   │
└────────────────────────────────────────────────────────────────┘

┌─ 거절된 신호 분석 ────────────────────────────────────────────┐
│  사유                      건수    실제 결과 (24h 후)          │
│  점수 미달 (3점 이하)      284     54% 손실 → 정확             │
│  슬리피지 초과              42     67% 손실 → 정확             │
│  FOMC 회피                  18     50% → 회피가 옳음            │
│  일일 손실 한도              5      80% 손실 → 매우 정확        │
└────────────────────────────────────────────────────────────────┘
```

### 11.4 거래 인스펙터 (개별 거래 클릭 시)

```
═══════════════════════════════════════════════════════════════
🔍 거래 상세: BTC LONG @ 2025-03-15 09:00
═══════════════════════════════════════════════════════════════

┌─ 차트 (진입/스탑/청산 마커) ─────────────────────────────────┐
│  [캔들 차트 + BB1 + BB2 + MA20 표시]                         │
│  📍 진입 9:00 @ 67,250                                       │
│  🟡 본전 스탑 11:00 @ 67,250                                 │
│  🟢 청산 13:00 @ 68,200 (+1.27R)                             │
└──────────────────────────────────────────────────────────────┘

┌─ 진입 근거 (5/7점) ─────────────────────────────────────────┐
│  ✅ DoubleBB_lower    ← 하단 더블비 터치                      │
│  ✅ Hammer            ← 망치형 캔들                           │
│  ✅ MA20_up           ← 20이평 우상향 (5봉)                   │
│  ✅ Support           ← 매물대 $67,180 근처                   │
│  ✅ TrendLine         ← 상승 추세선 지지                      │
│  ❌ RSI_div           ← 다이버전스 없음                       │
│  ❌ Level_break       ← 당일 저가 갱신 안 함                  │
└──────────────────────────────────────────────────────────────┘

┌─ 리스크 분석 ────────────────────────────────────────────────┐
│  Kelly: 0.04 → Half-Kelly: 0.02 → 포지션 크기: 0.15 BTC      │
│  리스크 금액: $112.5 (계좌의 1.13%)                          │
│  슬리피지 추정: 0.12% (✅ 안전)                               │
└──────────────────────────────────────────────────────────────┘

┌─ 이벤트 타임라인 ────────────────────────────────────────────┐
│  09:00:00  ENTRY  @ 67,250 (size 0.15, fee $7.56)            │
│  10:00:00  PRICE  67,180 (-0.11%)                            │
│  11:00:00  STOP_ADJUST → 67,250 (breakeven)                  │
│  12:00:00  PRICE  67,890 (+0.95%)                            │
│  13:00:00  STOP_ADJUST → 67,720 (lock 25%)                   │
│  13:00:00  EXIT   @ 68,200 (trailing stop, PnL +$142.5)      │
└──────────────────────────────────────────────────────────────┘
```

---

## 12. 라이브 페이퍼 트레이딩 모드

**같은 엔진 + WebSocket 데이터** = 실시간 검증.

### 12.1 데이터 흐름

```mermaid
sequenceDiagram
    participant U as 사용자
    participant UI as Streamlit UI
    participant LR as LivePaperRunner
    participant WS as LiveWebSocketFeed
    participant E as BacktestEngine
    participant B as Broadcaster

    U->>UI: 라이브 모드 시작
    UI->>LR: start(config)
    LR->>WS: subscribe(symbols, tf)
    loop 새 봉 마감마다
        WS-->>LR: candle (실시간)
        LR->>E: process_candle(candle)
        E-->>LR: events
        LR->>B: push(events)
        B->>UI: WebSocket update
        UI->>U: 실시간 갱신
    end
```

### 12.2 구현

```python
class LivePaperRunner:
    def __init__(self, config):
        self.engine = BacktestEngine(config)
        self.feed = LiveWebSocketFeed(config.symbols, config.timeframe)
        self.broadcaster = StreamlitBroadcaster()

    async def run(self):
        async for candle in self.feed.stream():
            events = self.engine.process_candle(candle)

            for event in events:
                self.broadcaster.push(event)

            self.broadcaster.update_portfolio(self.engine.portfolio)
```

### 12.3 라이브 화면 (목업)

```
🔴 LIVE PAPER TRADING — BTC, GOLD (실시간)

⏰ 2026-04-25 21:48:32 KST  (US Session)
💰 가상 잔고: $10,427 (+4.27%)
📊 진행 중인 포지션: 2개
🎯 오늘 거래: 3 (승 2, 패 1, +$127)

┌─ 실시간 신호 피드 ──────────────────────────────────────┐
│  [21:48:00] 📊 BTC EVAL → 점수 4 (임계값 5 미달, 거절)   │
│  [21:45:00] 🚪 GOLD EXIT @ 2,182 (+$45, trailing)        │
│  [21:30:00] 📍 GOLD ENTRY @ 2,160 (점수 5, LONG)         │
│  [21:00:00] 🛑 BTC FILTER → CPI 발표 30분 전 차단         │
└──────────────────────────────────────────────────────────┘

[차트 + 라이브 봉 / 진행 중인 신호 후보 표시]
```

---

## 13. 파라미터 튜닝 (Grid Search)

```python
def grid_search(base_config, param_grid, period):
    results = []
    combinations = list(itertools.product(*param_grid.values()))

    with ProcessPoolExecutor() as pool:
        futures = []
        for combo in combinations:
            cfg = base_config.copy()
            for key, val in zip(param_grid.keys(), combo):
                cfg.set(key, val)
            futures.append(pool.submit(run_backtest, cfg, period))

        for f in tqdm(futures):
            results.append(f.result())

    return pd.DataFrame(results).sort_values("expectancy_r", desc=True)
```

UI에서:

```
⚙️ Grid Search 설정

대상 파라미터:
  ☑ min_entry_score:      [4, 5, 6]
  ☑ bb_period:            [18, 20, 22]
  ☑ kelly_fraction:       [0.3, 0.5, 0.7]
  ☐ stop_strategy:        [breakeven_only, staged]

총 27개 조합 × 1년 데이터 = 약 15분 소요

[🚀 실행]   [기존 결과 보기]
```

결과는 **3D 히트맵**으로 시각화 (예: x축 점수, y축 BB기간, 색상 PF).

---

## 14. (참고) Phase 2: 텔레그램 승인형 주문 흐름

백테스트로 검증이 끝난 후 **Phase 2에서 도입**할 실거래 흐름. Phase 1 엔진이 그대로 사용됩니다.

### 14.1 시퀀스 다이어그램

```mermaid
sequenceDiagram
    participant SD as SignalDetector
    participant RM as RiskManager
    participant TG as Telegram
    participant U as User
    participant OE as OrderExecutor
    participant SM as StopManager

    SD->>RM: signal (score≥threshold)
    RM->>RM: Kelly + 슬리피지 검증
    RM->>TG: 알림 (Inline Keyboard)
    TG->>U: 푸시 알림
    alt 승인
        U->>TG: [✅ 승인] 클릭
        TG->>OE: execute(signal)
        OE->>OE: 거래소 주문 전송
        OE-->>SM: position_id
        SM->>SM: 트레일링 스탑 시작
        OE-->>TG: 체결 결과
        TG-->>U: 체결 메시지
    else 거절 / 타임아웃
        TG-->>U: 자동 취소 알림
    end
```

### 14.2 텔레그램 메시지 템플릿

```
🚨 매매 신호: BTCUSDT (LONG)

📊 신호 강도: 5/7 (✅ DoubleBB, ✅ Hammer, ✅ MA20↑, ✅ Support, ✅ TrendLine)
🕒 장: US Session (US-EU 겹침 중, ⚠️ 변동성 높음)
💰 진입가: $67,250 ~ $67,400
🛑 손절가: $66,500 (-1.1%, $750 리스크)
🎯 1차 목표: $68,500 (1.5R)

📐 포지션: 0.15 BTC (예수금 2.3%, Kelly 0.04)
💧 슬리피지: 0.12% (✅ 안전)
📉 일일 누적 손익: +$320 (한도까지 여유 $680)

[✅ 승인] [❌ 거절] [⚙️ 비중 조정]

⏰ 30초 내 미응답 시 자동 취소
```

### 14.3 승인 핸들러 (비동기 + 타임아웃)

```python
async def request_approval(signal_payload):
    msg = await telegram.send_signal_alert(signal_payload)
    pending_approvals[msg.id] = {
        "payload": signal_payload,
        "deadline": now() + timedelta(seconds=30),
    }

    try:
        decision = await wait_for_callback(msg.id, timeout=30)
    except TimeoutError:
        await telegram.edit_message(msg.id, "⏰ 시간 초과 - 자동 취소")
        return None

    if decision == "APPROVE":
        result = await order_executor.execute(signal_payload)
        await stop_manager.attach_trailing_stop(result.position_id)
        return result
    elif decision == "ADJUST":
        new_size = await ask_new_size_via_telegram(msg.id)
        signal_payload["size"] = new_size
        return await order_executor.execute(signal_payload)
    return None
```

---

## 15. 데이터 모델 (저장소 스키마)

```sql
-- SQLite: 거래 히스토리 (Kelly 통계용)
CREATE TABLE trades (
    id INTEGER PRIMARY KEY,
    symbol TEXT, side TEXT, entry_price REAL, exit_price REAL,
    size REAL, pnl REAL, pnl_r REAL,           -- R-multiple
    score INTEGER, reasons TEXT,                -- JSON: ["DoubleBB", "Hammer", ...]
    session TEXT, entered_at DATETIME, exited_at DATETIME,
    exit_reason TEXT                            -- 'target', 'stop', 'reverse_signal', '1h_rule'
);

CREATE TABLE signal_log (              -- 거절된 신호도 모두 기록 (튜닝용)
    id INTEGER PRIMARY KEY,
    detected_at DATETIME, symbol TEXT, side TEXT, score INTEGER,
    user_decision TEXT,                -- 'approved', 'rejected', 'timeout'
    realized_outcome TEXT              -- '24h 후 결과 backfill'
);
```

```redis
# Redis: 실시간 상태
positions:{symbol}        -> JSON 포지션 정보
daily_pnl:{date}          -> Float
session_state:{session}   -> JSON
```

---

## 16. 기술 스택 (확정)

| 영역 | 도구 | 이유 |
|------|------|------|
| **언어** | Python 3.11+ | 데이터/금융 생태계 |
| **데이터** | `ccxt`, `pandas`, `polars` | 거래소 추상화, 빠른 처리 |
| **지표** | `pandas_ta`, `ta-lib` | 검증된 지표 |
| **저장** | `parquet`, `sqlite`, `redis` | 빠른 시계열 / 메타 / 실시간 |
| **UI** | `streamlit` + `plotly` | 빠른 개발, 인터랙티브 차트 |
| **백테스트** | 자체 엔진 (`vectorbt` 참고) | 책 룰 정밀 구현 |
| **비동기** | `asyncio`, `aiohttp` | WebSocket 처리 |
| **테스트** | `pytest`, `hypothesis` | 룰 정확성 보장 |
| **컨테이너** | Docker + docker-compose | OpenClaw와 분리 |

---

## 17. 디렉토리 구조 제안

```
trading-bot/
├── CLAUDE.md
├── README.md
├── docker-compose.yml
├── pyproject.toml
├── docs/
│   ├── gemini-initial-spec.md       # 초기 기획 (보존)
│   ├── phase1-backtest-mvp-design.md # 본 문서
│   ├── trading-rules.md             # 책 매매법 정리본
│   └── backtest-guide.md            # 사용자 가이드
├── data/
│   ├── cache/                       # OHLCV parquet 캐시
│   └── runs/                        # 백테스트 결과
│       └── {run_id}/
│           ├── config.yaml
│           ├── trades.parquet
│           ├── events.jsonl
│           └── equity.parquet
├── src/
│   ├── core/
│   │   ├── engine.py                # BacktestEngine
│   │   ├── candle_buffer.py
│   │   ├── fake_exchange.py
│   │   └── event_logger.py
│   ├── data/
│   │   ├── historical_feed.py
│   │   ├── live_feed.py
│   │   └── validator.py
│   ├── strategy/
│   │   ├── indicators.py            # BB, MA, RSI, 매물대...
│   │   ├── candle_patterns.py       # 망치/도지/장대...
│   │   ├── trendline.py
│   │   └── signal_detector.py       # 더캔이지추격깨
│   ├── risk/
│   │   ├── kelly.py
│   │   ├── slippage.py
│   │   ├── position_sizer.py
│   │   └── filter_gate.py           # FOMC/NFP/CPI
│   ├── execution/
│   │   ├── stop_manager.py
│   │   └── runners/
│   │       ├── historical.py
│   │       └── live_paper.py
│   └── analytics/
│       ├── metrics.py
│       └── breakdowns.py
├── ui/
│   ├── app.py                       # Streamlit 메인
│   ├── pages/
│   │   ├── 1_backtest.py
│   │   ├── 2_results.py
│   │   ├── 3_live_paper.py
│   │   └── 4_tuning.py
│   └── components/
│       ├── chart.py
│       ├── trade_inspector.py
│       └── kpi_cards.py
└── tests/
    ├── test_indicators.py
    ├── test_signal_detector.py
    └── test_backtest_engine.py
```

---

## 18. 구현 로드맵 (8주)

```mermaid
gantt
    title Phase 1 백테스트 MVP 구현 로드맵
    dateFormat YYYY-MM-DD
    axisFormat %m/%d

    section 데이터 + 지표
    데이터 파이프라인 + 캐시         :w1, 2026-04-28, 7d
    지표 엔진 (BB/MA/패턴)          :w1b, after w1, 0d

    section 엔진 코어
    백테스트 엔진 + Fake Exchange    :w2, after w1, 7d
    SignalDetector + 이벤트 로깅    :w3, after w2, 7d

    section UI
    Streamlit - 설정/실행 페이지     :w4, after w3, 7d
    Streamlit - 결과 분석 대시보드   :w5, after w4, 7d

    section 라이브 / 튜닝
    라이브 페이퍼 트레이딩           :w6, after w5, 7d
    Grid Search + 파라미터 튜닝      :w7, after w6, 7d

    section Phase 2 준비
    텔레그램 승인 통합              :w8, after w7, 7d
```

| 주차 | 목표 | 결과물 |
|-----|------|-------|
| **1주** | 데이터 파이프라인 + 지표 엔진 | OHLCV 캐싱, BB/MA/패턴 검증 |
| **2주** | 백테스트 엔진 + Fake Exchange | CLI에서 단순 백테스트 동작 |
| **3주** | SignalDetector + 이벤트 로깅 | 1년 백테스트 → JSON 결과 |
| **4주** | Streamlit UI - 설정 + 실행 | 웹에서 백테스트 실행 |
| **5주** | Streamlit UI - 결과 분석 | 차트, KPI, 거래 인스펙터 |
| **6주** | 라이브 페이퍼 트레이딩 | WebSocket → UI 실시간 표시 |
| **7주** | Grid Search + 파라미터 튜닝 | 자동 최적화 |
| **8주** | Phase 2 준비 (텔레그램 승인 통합) | 실거래 전 마지막 검증 |

---

## 19. SuperClaude로 진행 시 추천 시퀀스

```
# 세션 1: 설계 정교화
/sc:brainstorm @docs/phase1-backtest-mvp-design.md
  "백테스트 우선 MVP로 재설계할 건데, 라이브와 동일 엔진을 쓰는 구조의 함정은?"

# 세션 2: 아키텍처 확정
/sc:design @docs/phase1-backtest-mvp-design.md
  "Streamlit + FastAPI + 백테스트 엔진의 상호작용 다이어그램 + 인터페이스 정의"
  @system-architect 사용

# 세션 3: 데이터 신뢰성
/sc:spec-panel
  "1년 OHLCV 데이터의 무결성 검증과 결측 처리 베스트프랙티스"

# 세션 4: 태스크 분해
/sc:pm
  "위 8주 로드맵을 1-3시간 단위 태스크로 분해, 의존성 그래프"

# 세션 5+: 구현
/sc:implement TASK.md의 첫 번째 태스크
/sc:test 작성한 모듈
/sc:analyze 코드 품질
```

---

## 20. 가장 중요한 결정 3가지

### ① UI 프레임워크: **Streamlit 추천**

- **이유**: 데이터 분석 UI는 Streamlit이 가장 빠름. Plotly로 인터랙티브 차트, 실시간 업데이트 지원
- **대안**: 더 화려한 UI를 원하면 → FastAPI + Next.js (개발 시간 3배)

### ② 백테스트 엔진: **자체 구현 추천**

- **이유**: `vectorbt`/`backtrader`는 빠르지만, 저자의 복잡한 룰(7개 근거 + 트레일링 + 세션별)을 표현하기 어려움
- **대안**: 단순 검증용으로 `vectorbt`도 병행 (교차 검증)

### ③ 데이터 소스: **Binance + Dukascopy 병행**

- **암호화폐**: Binance (CCXT)
- **해외선물(나스닥/골드/외환)**: Dukascopy (무료 historical) 또는 Polygon.io
- 책의 7개 종목은 대부분 해외선물이라 **Dukascopy 데이터 확보가 1주차 핵심 과제**

---

## 부록 A. 안전 장치 (실거래 전환 시 절대 빠지면 안 되는 것)

1. **킬 스위치** — 텔레그램 `/kill` 명령으로 모든 포지션 강제 청산
2. **이중 확인** — 큰 손실 후 다음 거래는 사용자 입력 한 번 더 요구
3. **DRY_RUN 모드** — 실거래 전 동일 코드로 종이거래 1주 의무
4. **연결 끊김 핸들러** — WS 재연결 동안 신규 진입 금지, 기존 포지션 스탑은 거래소 측에 위임
5. **시간 동기화** — NTP 강제, 캔들 마감 판정 오차 방지
6. **로그 분리** — 신호/주문/에러를 별도 파일, 일일 리포트 자동 발송

---

## 부록 B. 다음 액션

이 설계로 진행 시 추천 순서:

1. `gemini-initial-spec.md`를 새 설계 반영해서 업데이트 (또는 그대로 보존)
2. `docs/trading-rules.md`에 책 매매법 정리본 저장
3. `pyproject.toml` + 디렉토리 골격 생성
4. Claude CLI 인증 후 `/sc:brainstorm`으로 검증 시작

특히 **데이터 소스 결정 (Binance만? 해외선물 포함?)** 이 1주차 작업의 방향을 좌우합니다.
