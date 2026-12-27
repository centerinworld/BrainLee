"""스탁이지 Peak·Momentum Easy 규칙 — 검증된 매도 규칙과 매수 필요조건 후보의 단일 구현 (2026-10-27, 세션S).

근거·재검토 기록: docs/STOCKEASY_RECONCILIATION_20261027.md 'Claude 검증 원장' 절.
- 매도(지지됨, 사이트 매수일·매수가·연동 ETF 고정 조건부): 매수 다음 거래일부터
    장중 저가 ≤ 매수가 × (1 − 0.08)  → "손절"
    모멘텀: 연동 ETF 종가 < ETF 20일선 → "ETF_MA20하회"
    피크  : 종목 종가 < 종목 20일선    → "개별종목_20일선이탈"
  같은 날 겹치면 "손절"로 표기한다. 20일선 = 당일 종가 포함 단순평균(정의 B).
  전체 리플레이: 모멘텀 88.0%(351건), 피크 95.6%(364건) 날짜 일치.
- 매수(필요조건 후보 — 정밀도 낮음, 후보 순위 규칙 미발견): entry_* 함수는 "필요조건 통과"만 판정한다.
  매수 신호로 쓰지 말 것.

연구 스크립트(scripts/research/stockeasy_rule_replay.py 등)와 기준선 stockeasy_rules_v1이 이 모듈을 공유한다.
실주문·운영 신호에는 연결하지 않는다.
"""
from __future__ import annotations

STOP_PCT = 0.08
MA_N = 20

REASON_STOP = "손절"
REASON_ETF_MA = "ETF_MA20하회"
REASON_STOCK_MA = "개별종목_20일선이탈"


def sma(closes: list[float], i: int, n: int = MA_N) -> float | None:
    """i일 종가를 포함한 n일 단순평균(정의 B). 이력이 모자라면 None."""
    if i < n - 1 or i >= len(closes):
        return None
    return sum(closes[i - n + 1:i + 1]) / n


def stop_price(buy_price: float) -> float:
    return buy_price * (1 - STOP_PCT)


def sell_decision(strategy: str, buy_price: float, day_low: float | None, ref_close: float | None,
                  ref_ma20: float | None) -> str | None:
    """그날 매도 사유(없으면 None).

    strategy: "momentum"(ref = 연동 ETF) 또는 "peak"(ref = 종목 자신).
    day_low: 종목 장중 저가(없으면 손절 판정 생략). 손절이 20일선보다 먼저 표기된다.
    """
    if day_low is not None and day_low <= stop_price(buy_price):
        return REASON_STOP
    if ref_close is not None and ref_ma20 is not None and ref_close < ref_ma20:
        return REASON_ETF_MA if strategy == "momentum" else REASON_STOCK_MA
    return None


def first_sell(strategy: str, buy_date: str, buy_price: float, stock: list[tuple[str, float, float]],
               ref: list[tuple[str, float]]) -> tuple[str | None, str | None]:
    """매수 다음 거래일부터 첫 매도일과 사유. stock = [(date, close, low)], ref = [(date, close)] (날짜 오름차순).

    ref 가격이 없는 날은 20일선 판정을 하지 않는다(손절만 본다) — 가격 공백을 '보유 유지'로 단정하지 않으려면
    호출자가 공백일을 따로 기록해야 한다.
    """
    ref_dates = [d for d, _ in ref]
    ref_closes = [c for _, c in ref]
    pos = {d: k for k, d in enumerate(ref_dates)}
    for d, _close, low in stock:
        if d <= buy_date:
            continue
        k = pos.get(d)
        rc = ref_closes[k] if k is not None else None
        rm = sma(ref_closes, k) if k is not None else None
        why = sell_decision(strategy, buy_price, low, rc, rm)
        if why:
            return d, why
    return None, None


def entry_necessary_momentum(stock_closes: list[float], i: int, etf_closes: list[float], j: int,
                             rs1_pct: float | None, floor: float = 0.97, rs1_min: float = 72.0) -> bool:
    """모멘텀 매수 필요조건 후보(구 모멘텀 333건 기준): ETF 종가 > ETF 20일선, 종목 종가 ≥ 20일선×0.97,
    RS1(21거래일 수익률 시장 백분위) ≥ 72. 충분조건 아님."""
    em, sm = sma(etf_closes, j), sma(stock_closes, i)
    if em is None or sm is None:
        return False
    if not (etf_closes[j] > em and stock_closes[i] >= sm * floor):
        return False
    return rs1_pct is None or rs1_pct >= rs1_min


def load_price_factors(conn, codes, krx_verified: bool = False) -> dict[str, list[tuple[str, float]]]:
    """확정된 주식 수 변동(무상증자·분할 등) 계수. price_history는 원가격이라 권리락 전후 20일선이 왜곡된다
    (2026-10-28 실측: 347850 디앤디파마텍 2025-11-13 1:3 무상증자 → 20일선 대비 −58%로 오판).
    같은 주식 수 변동이 두 번 기록된 경우(권리락일·상장일)는 가장 이른 날짜 한 번만 쓴다.
    krx_verified: KRX 기준가 배율과 맞지 않는 계수(소각·제3자배정·날짜 오류)를 먼저 뺀다(2026-12-27).
    기본값이 꺼짐인 것은 규칙을 고정한 피크 예측 기록(stockeasy_peak_forward, 자체 gap_multiplier 확인)을 바꾸지 않기 위해서다."""
    from price_factor_check import verified
    out: dict[str, list[tuple[str, float]]] = {}
    codes = list(codes)
    for k in range(0, len(codes), 200):
        chunk = codes[k:k + 200]
        rows = conn.execute(
            f"""SELECT stock_code, event_date, old_shares, new_shares, backward_price_factor FROM corporate_action_events
                WHERE adjustment_status='factor_confirmed' AND backward_price_factor > 0 AND backward_price_factor <> 1
                AND stock_code IN ({','.join('?' * len(chunk))}) ORDER BY stock_code, event_date""", chunk).fetchall()
        if krx_verified:
            rows = [r for *_, r in verified(conn, [(r[0], r[1], r[4], r) for r in rows])]
        seen = set()
        for code, d, old, new, f in rows:
            key = (code, old, new)
            if key in seen:
                continue
            seen.add(key)
            out.setdefault(code, []).append((str(d)[:10], float(f)))
    return out


def adjust_prices(dates: list[str], values: list[float], factors: list[tuple[str, float]],
                  ref: list[float] | None = None) -> list[float]:
    """권리락일 이전 가격에 계수를 곱해 수정주가로 맞춘다(같은 단위로 20일선 비교).

    price_history는 종목마다 이미 수정된 것과 원가격이 섞여 있다(price_basis 'adjusted_intended_mixed_risk').
    그래서 권리락일 종가 / 전일 종가가 계수와 ±30% 안으로 실제로 끊긴 경우에만 적용한다 — 이미 수정된 계열에
    계수를 또 곱하면 오히려 왜곡된다(2026-10-28 전 종목 적용 시 피크 95.6→91.5%로 악화 확인).
    ref: 끊김 판정에 쓸 종가 계열(저가 계열을 조정할 때 종가로 판정). 없으면 values."""
    if not factors:
        return values
    base = ref if ref is not None else values
    adj = list(values)
    for ev_date, f in factors:
        i = next((k for k, d in enumerate(dates) if d >= ev_date), None)
        if i is None or i == 0 or not base[i - 1]:
            continue
        if abs((base[i] / base[i - 1]) / f - 1) > 0.3:
            continue  # 원가격 끊김이 없음 = 이미 수정된 계열
        for k in range(i):
            adj[k] *= f
    return adj
