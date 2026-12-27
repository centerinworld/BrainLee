#!/usr/bin/env python3
"""DART CF D&A whitelist selection, kept pure for unit testing."""
from __future__ import annotations

EXCLUDE=('투자부동산','손상','누계액','누계','대손','상각후원가','판관비','판매비','관리비','제조원가','매출원가','원가')
BASE_EXACT=('감가상각비','유형자산감가상각비')
INTANGIBLE=('무형자산상각비','개발비상각비','무형자산의상각',
            '선급비용상각비','장기선급비용및기타비유동자산상각비',
            '장기선급비용 및 기타비유동자산상각비')
ROU=('사용권자산감가상각비','사용권자산상각비')
COMBINED=('감가상각비및무형자산상각비','감가상각비와상각비',
          '유무형자산감가상각비','유무형자산상각비','유형자산및무형자산상각')
def n(v): return str(v or '').replace(' ','').replace('\u00a0','')
def usable(r):
    nm=n(r.get('account_nm')); aid=str(r.get('account_id') or '')
    if r.get('sj_div') not in (None,'CF') and '현금흐름' not in n(r.get('sj_nm')): return False
    if any(x in nm for x in EXCLUDE): return False
    return bool(nm) and ('감가상각' in nm or '상각비' in nm or '상각' in nm or 'depreciation' in aid.lower() or 'amortization' in aid.lower())
def select_da_rows(raw):
    rows=[r for r in raw if usable(r)]
    combined=[r for r in rows if any(x in n(r.get('account_nm')) for x in COMBINED)]
    base=[r for r in rows if n(r.get('account_nm')) in BASE_EXACT]
    integer=[r for r in rows if any(x in n(r.get('account_nm')) for x in INTANGIBLE)]
    rou=[r for r in rows if any(x in n(r.get('account_nm')) for x in ROU)]
    if combined: return {'mode':'combined_total','depreciation':combined[:1],'amortization':combined[:1],'account_rows':combined[:1]}
    if not base: return {'mode':'missing_base','depreciation':[],'amortization':[],'account_rows':[]}
    # A separate ROU depreciation line is included in the amortization total per policy;
    # investment-property and expense-allocation lines were excluded above.
    total=base[:1]+integer+rou
    return {'mode':'base_plus_components','depreciation':base[:1],'amortization':total,'account_rows':total}
def value(rows, key):
    vals=[]
    for r in rows:
        try: vals.append(float(str(r.get(key) or '').replace(',','')))
        except (TypeError,ValueError): pass
    return sum(vals) if vals else None

def extract_da_value(raw, key='thstrm_amount'):
    """Extract D&A from CF adjustment rows; no selected row means NULL."""
    selected=select_da_rows(raw)
    return value(selected['account_rows'], key)
