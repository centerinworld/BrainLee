from routes.tenbagger import get_stock_extra_data


def test_q4_payload_keeps_inventory_but_withholds_material_cost(monkeypatch):
    class Row(dict):
        __getattr__ = dict.__getitem__

    class Conn:
        def execute(self, sql, params=()):
            if "FROM dart_cost_quarterly" in sql:
                return type("Result", (), {"fetchall": lambda self: [
                    Row(fiscal_year=2025, fiscal_quarter=4, material_cost_krw=900000000,
                        inventory_assets_krw=1200000000, report_type="CFS"),
                    Row(fiscal_year=2025, fiscal_quarter=3, material_cost_krw=700000000,
                        inventory_assets_krw=1100000000, report_type="CFS"),
                ]})()
            return type("Result", (), {
                "fetchall": lambda self: [],
                "fetchone": lambda self: None,
            })()

        def close(self):
            pass

    monkeypatch.setattr("routes.tenbagger._get_conn", lambda: Conn())
    payload = get_stock_extra_data("000000")
    q4, q3 = payload["cost_quarterly"]
    assert q4["material_cost"] is None
    assert q4["material_cost_basis"] == "unavailable"
    assert q4["inventory"] == 12.0
    assert q3["material_cost_basis"] == "quarterly"
    assert q3["material_cost"] == 7.0
