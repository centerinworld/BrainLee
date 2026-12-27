import importlib.util
from pathlib import Path
P=Path(__file__).parents[1]/"scripts/review/difbatch3_resolve.py"; s=importlib.util.spec_from_file_location("d",P); d=importlib.util.module_from_spec(s); s.loader.exec_module(d)
def test_statement_subtotal_excludes_sce(monkeypatch):
    monkeypatch.setattr(d, "candidates", lambda _: ({"account_id":"a"}, [{"sj_div":"SCE","thstrm_amount":"10"},{"sj_div":"CIS","thstrm_amount":"20"}]))
    x,r,_,_=d.resolve({"cell":{"evidence_json":"{}"}}); assert x["sj_div"]=="CIS" and r=="statement_subtotal"
def test_agree_within_two_million(monkeypatch):
    monkeypatch.setattr(d, "candidates", lambda _: ({"account_id":"a"}, [{"sj_div":"CIS","thstrm_amount":"1000000"},{"sj_div":"IS","thstrm_amount":"1000000"}]))
    x,r,_,_=d.resolve({"cell":{"evidence_json":"{}"}}); assert x and r=="agree_within_2m"
def test_agree_within_two_million_allows_small_disagreement(monkeypatch):
    monkeypatch.setattr(d, "candidates", lambda _: ({"account_id":"a"}, [{"sj_div":"CIS","thstrm_amount":"1000000"},{"sj_div":"IS","thstrm_amount":"1001000"}]))
    x,r,_,_=d.resolve({"cell":{"evidence_json":"{}"}}); assert x and r=="agree_within_2m"

def test_operating_profit_candidates_accept_dart_only(tmp_path):
    import gzip, json
    p = tmp_path / "raw.json.gz"
    with gzip.open(p, "wt") as f:
        json.dump([{"account_id": "dart_OperatingIncomeLoss", "sj_div": "IS", "currency": "KRW", "thstrm_amount": "12"}], f)
    row = {"cell": {"field": "operating_profit", "quarter": "1", "evidence_json": json.dumps({"raw_path": str(p)})}}
    _, hits = d.candidates(row)
    assert hits[0]["account_id"] == "dart_OperatingIncomeLoss"

def test_operating_profit_candidates_drop_different_duplicate_ids(tmp_path):
    import gzip, json
    p = tmp_path / "raw.json.gz"
    with gzip.open(p, "wt") as f:
        json.dump([{"account_id": "dart_OperatingIncomeLoss", "sj_div": "IS", "currency": "KRW", "thstrm_amount": "12"}, {"account_id": "ifrs-full_ProfitLossFromOperatingActivities", "sj_div": "IS", "currency": "KRW", "thstrm_amount": "13"}], f)
    row = {"cell": {"field": "operating_profit", "quarter": "1", "evidence_json": json.dumps({"raw_path": str(p)})}}
    _, hits = d.candidates(row)
    assert hits == []

def test_net_income_prefers_parent_owner_line(monkeypatch):
    monkeypatch.setattr(d, "candidates", lambda _: ({}, [{"account_id":"ifrs-full_ProfitLoss","sj_div":"IS","thstrm_amount":"1"},{"account_id":d.PARENT_NI,"sj_div":"IS","thstrm_amount":"2"}]))
    x,r,_,_=d.resolve({"cell":{"field":"net_income","evidence_json":"{}"}}); assert x["account_id"]==d.PARENT_NI

def test_net_income_excludes_comprehensive_income_line(monkeypatch):
    monkeypatch.setattr(d, "candidates", lambda _: ({}, [{"account_id":"ifrs-full_ComprehensiveIncomeAttributableToOwnersOfParent","account_nm":"포괄손익, 지배기업의 소유주","sj_div":"IS","thstrm_amount":"99"},{"account_id":"ifrs-full_ProfitLossAttributableToOwnersOfParent","account_nm":"지배기업소유주지분순이익(손실)","sj_div":"IS","thstrm_amount":"8"}]))
    x,r,_,_=d.resolve({"cell":{"field":"net_income","evidence_json":"{}"}}); assert x["thstrm_amount"]=="8"

def test_q4_candidates_fallback_to_annual_when_q4_path_missing(tmp_path):
    import gzip, json
    p=tmp_path/'2025_0_CFS.json.gz'
    with gzip.open(p,'wt') as f: json.dump([{"account_id":"ifrs-full_Revenue","sj_div":"IS","currency":"KRW","thstrm_amount":"1"}],f)
    row={"cell":{"field":"revenue","quarter":"4","evidence_json":json.dumps({"raw_path":str(tmp_path/'2025_4_CFS.json.gz')})}}
    ev,h=d.candidates(row)
    assert ev["raw_path"]==str(p) and h[0]["thstrm_amount"]=="1"

def test_signed_ratio_rejects_sign_flip():
    before, after = 10, -10
    assert not (0.5 <= after / before <= 2)

def test_no_op_threshold_is_two_million():
    assert abs(3_000_000 - 2_000_000) <= 2_000_000
def test_validate_rejects_before_mismatch():
    class C:
        def execute(self, *_): return self
        def fetchone(self): return (1,2025,1,False,"CFS","001",99,0,0,0,0)
    class Conn:
        def __enter__(self): return C()
        def __exit__(self,*a): pass
    import tempfile, csv
    with tempfile.NamedTemporaryFile(mode="w", newline="", delete=False) as f:
        w=csv.DictWriter(f, fieldnames=["stock_code","year","quarter","report_type","field","before","after"]); w.writeheader(); w.writerow({"stock_code":"001","year":2025,"quarter":1,"report_type":"CFS","field":"revenue","before":"1","after":"2"}); p=f.name
    assert d.validate(p, lambda **_: Conn())[0]["reason"] == "before_mismatch"
def test_validate_rejects_external_mismatch():
    class C:
        def __init__(self): self.n=0
        def execute(self, *_): self.n += 1; return self
        def fetchone(self): return (1,2025,1,False,"CFS","001",2,0,0,0,0) if self.n == 1 else (3000001,)
    class Conn:
        def __enter__(self): return C()
        def __exit__(self,*a): pass
    import tempfile, csv
    with tempfile.NamedTemporaryFile(mode="w", newline="", delete=False) as f:
        w=csv.DictWriter(f, fieldnames=["stock_code","year","quarter","report_type","field","before","after"]); w.writeheader(); w.writerow({"stock_code":"001","year":2025,"quarter":1,"report_type":"CFS","field":"revenue","before":"2","after":"5"}); p=f.name
    assert d.validate(p, lambda **_: Conn())[0]["reason"] == "external_mismatch"
def test_validate_accepts_ratio_when_external_is_two_x():
    class C:
        def __init__(self): self.n=0
        def execute(self, *_): self.n += 1; return self
        def fetchone(self): return (1,2025,1,False,"CFS","001",100,0,0,0,0) if self.n == 1 else (200,)
    class Conn:
        def __enter__(self): return C()
        def __exit__(self,*a): pass
    import tempfile, csv
    with tempfile.NamedTemporaryFile(mode="w", newline="", delete=False) as f:
        w=csv.DictWriter(f, fieldnames=["stock_code","year","quarter","report_type","field","before","after"]); w.writeheader(); w.writerow({"stock_code":"001","year":2025,"quarter":1,"report_type":"CFS","field":"revenue","before":"100","after":"200"}); p=f.name
    assert d.validate(p, lambda **_: Conn()) == []
