import ast
import sqlite3
from pathlib import Path


def _cte_from_route():
    tree = ast.parse((Path(__file__).parents[1] / "routes" / "tenbagger.py").read_text())
    assignment = next(
        node for node in tree.body
        if isinstance(node, ast.Assign)
        and any(isinstance(target, ast.Name) and target.id == "_TREASURY_CURRENT_CTE"
                for target in node.targets)
    )
    return ast.literal_eval(assignment.value)


def test_correction_replaces_original_and_withdrawal_is_excluded():
    conn = sqlite3.connect(":memory:")
    conn.execute("""CREATE TABLE treasury_buyback (
        stock_code TEXT, corp_name TEXT, rcept_no TEXT, rcept_dt TEXT,
        event_type TEXT, report_nm TEXT, event_class TEXT
    )""")
    conn.executemany("INSERT INTO treasury_buyback VALUES (?,?,?,?,?,?,?)", [
        ("019170", "A", "20251125000545", "2025-11-25", "취득결정", "자기주식 취득 결정", "취득결정"),
        ("019170", "A", "20251201000111", "2025-12-01", "취득결정", "[기재정정] 자기주식 취득 결정", "취득결정"),
        ("019170", "A", "20251202000111", "2025-12-02", "취득결정", "[기재정정] 자기주식 취득 결정", "취득결정"),
        ("019170", "A", "20251203000111", "2025-12-03", "취득결정", "자기주식 취득 결정 철회", "취득결정"),
        ("019170", "A", "20251126000545", "2025-11-26", "소각", "주식소각 결정", "소각"),
    ])
    rows = conn.execute(_cte_from_route() +
                        "SELECT rcept_no, report_nm FROM treasury_current ORDER BY rcept_no").fetchall()
    assert rows == [
        ("20251126000545", "주식소각 결정"),
        ("20251202000111", "[기재정정] 자기주식 취득 결정"),
    ]


def test_separate_report_families_and_unmatched_correction_are_preserved():
    conn = sqlite3.connect(":memory:")
    conn.execute("""CREATE TABLE treasury_buyback (
        stock_code TEXT, corp_name TEXT, rcept_no TEXT, rcept_dt TEXT,
        event_type TEXT, report_nm TEXT, event_class TEXT
    )""")
    conn.executemany("INSERT INTO treasury_buyback VALUES (?,?,?,?,?,?,?)", [
        ("X", "A", "1", "2025-01-01", "처분", "보고서A", "처분"),
        ("X", "A", "2", "2025-02-01", "처분", "보고서B", "처분"),
        ("X", "A", "3", "2025-03-01", "처분", "[기재정정]보고서A", "처분"),
        ("Y", "B", "4", "2025-04-01", "소각", "[정정]주식소각결정", "소각"),
    ])
    rows = conn.execute(_cte_from_route() +
                        "SELECT rcept_no FROM treasury_current ORDER BY rcept_no").fetchall()
    assert rows == [("2",), ("3",), ("4",)]
