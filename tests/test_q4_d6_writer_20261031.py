import q4_d6_writer as w

class C:
    def __init__(self): self.calls=[]
    def execute(self, q, p=()):
        self.calls.append((q,p))
        class R:
            def fetchone(self): return None
        return R()

def test_q3_raw_missing_is_held(monkeypatch):
    monkeypatch.setattr(w, '_raw_cf', lambda *a, **k: None)
    monkeypatch.setattr(w, '_raw_financial', lambda *a, **k: None)
    monkeypatch.setattr(w, 'expected_financial_fnguide_basis', lambda *a, **k: 1)
    assert w.build_q4(C(), '000001', 2026, 'CFS')['reason']=='ANNUAL_OR_Q3_RAW_MISSING'

def test_annual_raw_missing_is_held_to_prevent_basis_mix(monkeypatch):
    monkeypatch.setattr(w, '_raw_cf', lambda *a, **k: None if a[2] == 0 else 10)
    monkeypatch.setattr(w, '_raw_financial', lambda *a, **k: None if a[2] == 0 else 10)
    monkeypatch.setattr(w, 'expected_financial_fnguide_basis', lambda *a, **k: 1)
    assert w.build_q4(C(), '000001', 2026, 'CFS')['reason']=='ANNUAL_OR_Q3_RAW_MISSING'

def test_cash_flow_fields_are_explicit_and_p_and_l_fields_are_not_cash_flow():
    assert set(w.CF_FIELDS) == {'operating_cf', 'investing_cf', 'financing_cf', 'capex'}
    assert set(w.CF_FIELDS) == w.CF
    assert {'revenue', 'operating_profit', 'net_income'}.isdisjoint(w.CF)
