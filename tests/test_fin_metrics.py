from fin_metrics import eps, per, shares_asof_detail

class C:
    def __init__(self): self.n=0
    def execute(self, sql, args=()):
        class R:
            def __init__(self, vals): self.vals=vals
            def fetchall(self): return self.vals
            def fetchone(self): return self.vals[0] if self.vals else None
        if 'FROM security_share_history' in sql: return R([(100,)]); 
        if 'FROM stock_universe' in sql: return R([])
        if 'total_equity' in sql: return R([(500,)] )
        return R([(2026,4,1000,100,50,'CFS'),(2026,3,900,90,45,'CFS'),(2026,2,800,80,40,'CFS'),(2026,1,700,70,35,'CFS')])

def test_eps_uses_four_quarters_and_asof_shares():
    assert eps(C(),'000000','2026-10-30') == 170/100

def test_per_rejects_negative_eps():
    class N(C):
        def execute(self,sql,args=()):
            r=super().execute(sql,args)
            if 'FROM financial_data' in sql: return type(r)([(2026,4,1,1,-50,'CFS'),(2026,3,1,1,-45,'CFS'),(2026,2,1,1,-40,'CFS'),(2026,1,1,1,-35,'CFS')])
            return r
    assert per(N(),'000000','2026-10-30',100) is None

def test_foreign_currency_is_unresolved():
    from fin_metrics import ttm
    assert ttm(C(), '950170', '2026-10-30', currency='USD') is None


def test_ttm_diagnostic_rejects_mixed_statement_basis():
    from fin_metrics import ttm_diagnostic

    class Mixed(C):
        def execute(self, sql, args=()):
            r = super().execute(sql, args)
            if 'FROM financial_data' in sql:
                return type(r)([(2026, 4, 1, 1, 10, 'CFS'),
                                (2026, 3, 1, 1, 10, 'CFS'),
                                (2026, 2, 1, 1, 10, 'CFS')])
            return r
    value, reason = ttm_diagnostic(Mixed(), '000000', '2026-10-30')
    assert value is None and reason == 'MISSING_SAME_FS_QUARTER'

def test_shares_asof_detail_marks_history_and_fallback():
    assert shares_asof_detail(C(), '000000', '2026-10-30') == (100.0, 'HISTORY')
    class F(C):
        def execute(self, sql, args=()):
            if 'security_share_history' in sql: return type('R', (), {'fetchone': lambda s: None})()
            if 'stock_universe' in sql: return type('R', (), {'fetchone': lambda s: (200,)})()
            return super().execute(sql,args)
    assert shares_asof_detail(F(), '000000', '2026-10-30') == (200.0, 'FALLBACK')
