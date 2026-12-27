from write_protection import protected, safe_update

class C:
    def __init__(self, row): self.row=row; self.calls=[]
    def execute(self, sql, args=()):
        self.calls.append((sql,args))
        class R:
            description=[("id",), ("data_source",), ("volume",), ("value",)]
            def __init__(self, row): self.row=row
            def fetchone(self): return self.row
            def fetchall(self): return []
        return R(self.row if len(self.calls) == 1 else None)

def test_marker_and_null_zero_are_blocked_and_normal_updates():
    assert protected({"data_source":"dart+fixed170_20261030"})
    assert protected({"data_source":"dart+dart_capex_ppe"})
    c=C((1,"raw",10,5)); assert not safe_update(c,"x",1,{"value":None})["updated"]
    c=C((1,"raw",10,5)); assert not safe_update(c,"x",1,{"value":0})["updated"]
    c=C((1,"raw",10,5)); assert safe_update(c,"x",1,{"value":7})["updated"]

def test_supply_zero_only_allowed_when_volume_zero():
    c=C((1,"raw",10,5)); assert not safe_update(c,"price_history",1,{"inst_net_buy":0})["updated"]
    c=C((1,"raw",0,5)); assert safe_update(c,"price_history",1,{"inst_net_buy":0})["updated"]
