"""FnGuide-basis derived metrics (draft; consumers are not switched yet).

Policy: CFS first, net_income is the parent-attributable value already normalized
by fin_norm, TTM is four consecutive single-quarter rows, and the stored Q4 row
must be the D-6 (annual minus Q3 YTD) value.  Shares are resolved as-of the
requested date from security_share_history, falling back to stock_universe only
when no history row exists.  All monetary inputs are KRW; callers must not
silently use a foreign-currency row.
"""
from __future__ import annotations
from datetime import date

def _asof(d):
    return str(d or date.today())[:10]

def shares_asof(conn, code, asof):
    return shares_asof_detail(conn, code, asof)[0]

def shares_asof_detail(conn, code, asof):
    """Return ``(shares, source)``; source is HISTORY or FALLBACK."""
    r = conn.execute("""SELECT shares_issued FROM security_share_history
                       WHERE stock_code=%s AND effective_from<=%s
                       AND (effective_to IS NULL OR effective_to>=%s)
                       ORDER BY effective_from DESC LIMIT 1""", (code, _asof(asof), _asof(asof))).fetchone()
    if r and r[0]: return float(r[0]), 'HISTORY'
    r = conn.execute("SELECT shares_issued FROM stock_universe WHERE stock_code=%s", (code,)).fetchone()
    return (float(r[0]), 'FALLBACK') if r and r[0] else (None, 'MISSING')

def ttm_diagnostic(conn, code, asof, report_type='CFS', currency='KRW'):
    """Return ``(TTM payload, reason)`` without ever mixing statement bases."""
    if str(currency or 'KRW').upper() != 'KRW':
        return None, 'CCY_NOT_KRW'
    rows = conn.execute("""SELECT year,quarter,revenue,operating_profit,net_income,report_type
      FROM financial_data
      WHERE stock_code=%s AND is_annual=false AND quarter BETWEEN 1 AND 4
        AND report_type=%s
      ORDER BY year DESC,quarter DESC,id DESC LIMIT 4""", (code, report_type)).fetchall()
    if len(rows) != 4:
        return None, 'MISSING_SAME_FS_QUARTER'
    periods = [(int(r[0]), int(r[1])) for r in rows]
    idx = sorted(y * 4 + q for y, q in periods)
    if idx != list(range(idx[0], idx[0] + 4)):
        return None, 'NONCONSECUTIVE_SAME_FS_QUARTER'
    if any(r[2] is None or r[3] is None or r[4] is None for r in rows):
        return None, 'NULL_SAME_FS_VALUE'
    shares = shares_asof(conn, code, asof)
    if shares is None:
        return None, 'SHARES_MISSING'
    return {'periods': periods, 'report_type': report_type,
            'revenue': sum(float(r[2]) for r in rows),
            'operating_profit': sum(float(r[3]) for r in rows),
            'net_income': sum(float(r[4]) for r in rows), 'shares': shares}, None


def ttm(conn, code, asof, report_type='CFS', currency='KRW'):
    """Return four consecutive quarterly KRW rows ending on/before asof."""
    return ttm_diagnostic(conn, code, asof, report_type, currency)[0]

def eps(conn, code, asof):
    x=ttm(conn,code,asof); return None if not x or not x['shares'] else x['net_income']/x['shares']
def bps(conn, code, asof):
    sh=shares_asof(conn,code,asof)
    r=conn.execute("""SELECT total_equity FROM financial_data WHERE stock_code=%s
                     AND report_type='CFS' AND total_equity IS NOT NULL
                     ORDER BY year DESC,quarter DESC,id DESC LIMIT 1""",(code,)).fetchone()
    return None if not sh or not r or r[0] is None else float(r[0])/sh
def per(conn, code, asof, price):
    e=eps(conn,code,asof); return None if not e or e<=0 or price is None else float(price)/e
def pbr(conn, code, asof, price):
    b=bps(conn,code,asof); return None if not b or b<=0 or price is None else float(price)/b
def roe(conn, code, asof):
    x=ttm(conn,code,asof); b=bps(conn,code,asof); return None if not x or not b or b==0 else x['net_income']/b
