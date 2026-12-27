"""확정 가격 계수가 KRX 기준가와 맞는지 확인하는 단일 구현 (2026-12-27).

정답 배율 = (stock_price_daily 종가 − 전일대비) ÷ 전일 종가. KRX가 권리락·병합·분할일에 정한 기준가에서 나온다.
시가·종가 단절로 보면 1.09 같은 작은 계수(자사주 소각·제3자배정)가 평소 변동과 구분되지 않아 그대로 적용됐다.
근거: docs/CORPORATE_ACTION_FACTOR_AUDIT_20261227.md
"""
from __future__ import annotations

import math
import sqlite3

CHUNK = 400


def matches(ratio: float, factor: float, open_is_base: bool = False) -> bool:
    """로그 기준 10%(최소 1.2%) 안이면 일치. 감자 재개일처럼 시초가가 기준가인 날은 배율에 시장가가 섞여 큰 계수의 방향만 본다.
    기준가가 바뀌지 않은 날(호가 반올림 0.5% 안)은 계수가 아무리 작아도 불일치다."""
    lf, lr = math.log(factor), math.log(ratio)
    if abs(lr) <= 0.005:
        return False
    return abs(lr - lf) <= max(0.1 * abs(lf), 0.012) or (open_is_base and abs(lf) > 0.26 and lf * lr > 0)


def krx_ratios(conn, pairs) -> dict | None:
    """{(종목, 'YYYY-MM-DD'): (기준가 배율, 시초가=기준가)}. 그날이나 직전 거래일 행이 없으면 빠진다. 원자료 표가 없으면 None."""
    keys = sorted({(str(c), str(d)[:10].replace("-", "")) for c, d in pairs})
    out = {}
    for i in range(0, len(keys), CHUNK):
        part = keys[i:i + CHUNK]
        try:
            rows = conn.execute(
                f"""SELECT s.stock_code, s.bas_dt, s.open_price, s.close_price, s.vs, p.close_price
                    FROM stock_price_daily s JOIN stock_price_daily p ON p.stock_code=s.stock_code
                     AND p.bas_dt=(SELECT MAX(c.bas_dt) FROM stock_price_daily c WHERE c.bas_dt<s.bas_dt)
                    WHERE (s.stock_code, s.bas_dt) IN (VALUES {','.join(['(?,?)'] * len(part))})""",
                [x for k in part for x in k]).fetchall()
        except sqlite3.OperationalError:  # 합성 테스트 DB
            return None
        for code, d, o, c, vs, pc in rows:
            if c and pc and vs is not None and c > vs:
                base = float(c) - float(vs)
                out[(str(code), f"{d[:4]}-{d[4:6]}-{d[6:8]}")] = (base / float(pc), abs(base - float(o or 0)) < 1e-6)
    return out


def krx_check(conn, events) -> list:
    """events: [(종목, 날짜, 계수, ...)] → 각각 True(일치)·False(불일치)·None(확인 불가)."""
    r = krx_ratios(conn, [(e[0], e[1]) for e in events])
    if r is None:
        return [None] * len(events)
    hit = [r.get((str(e[0]), str(e[1])[:10])) for e in events]
    return [None if h is None else matches(h[0], float(e[2]), h[1]) for h, e in zip(hit, events)]


def verified(conn, events) -> list:
    """KRX와 맞지 않는 계수를 뺀다. 하루의 단절은 하나이므로 같은 날 맞는 계수가 여럿이면 첫 건만 남긴다.

    확인 불가(원자료는 다음 영업일 아침에 들어온다)는 남긴다 — 호출한 쪽의 기존 가격 검사가 판단한다."""
    out, seen = [], set()
    for e, ok in zip(events, krx_check(conn, events)):
        key = (str(e[0]), str(e[1])[:10])
        if ok is False or (ok and key in seen):
            continue
        if ok:
            seen.add(key)
        out.append(e)
    return out
