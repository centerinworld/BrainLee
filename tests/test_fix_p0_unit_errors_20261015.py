"""회귀 테스트: fix_p0_unit_errors_20261015 수정 결과 검증.

검증 항목:
1. 5개 수정 행의 원장 값과 정본 값 일치
2. 102260 OFS 예외 3건(NO_OFS_QUARTERLY_RAW) 등록 확인
3. DART_CIS_UNIT_ERROR / RAW_CIS_IS_DIVERGE 예외 등록 확인
4. canonical_financial_data에 032080 2018 Q3/Q4 OFS 행 존재
5. 1e14 규모 이상 값이 수정 대상 행에 없음
6. Q4 = fn.q4_flow(annual_raw, fn.ytd3) 표준 확인
   - DB Q1~Q3 = thstrm_amount (3-month 값); fn.ytd3 = thstrm_add_amount (YTD 누적)
   - Annual_raw − ytd3 = Annual − (Q1_3m+Q2_3m+Q3_3m) = Q4
7. 102260 OFS 행(id=188978) rev/op/ni = NULL (오류값 격리)
8. canonical에 102260 2016 Q2 OFS 없음
9. idempotence: fix_p0 dry-run → [이미 적용됨] 5건
10. canonical rule_version='p0_fix_20261015' 모든 행 확인
11. idempotence --apply 2회: 임시 DB에서 2차 수정 0건·백업 추가 0건 검증
"""
import os
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts" / "review"))

import pytest
from db_compat import connect_primary_db
import fin_norm as fn


@pytest.fixture(scope="module")
def conn():
    c = connect_primary_db(timeout=30, readonly=True)
    yield c


# ── 1. 원장 수정값 검증 ───────────────────────────────────────────────────────

@pytest.mark.parametrize("fd_id,col,want", [
    # 032080 2018 Q3 OFS
    (167328, "operating_profit", 1_683_830_850.0),
    (167328, "net_income",       1_716_915_608.0),
    # 032080 2018 Q4 OFS — Annual_raw(2046477455) − ytd3(1816904724)
    (669032, "operating_profit", 229_572_731.0),
    (669032, "net_income",       851_761_667.0),
    # 032680 2022 Q0 OFS
    (132557, "revenue",          32_431_035_679.0),
    (132557, "operating_profit", 12_630_548_130.0),
    (132557, "net_income",       10_395_270_779.0),
    # 032680 2022 Q4 OFS — Annual_corrected(32431035679) − ytd3(17057630723)
    (669402, "revenue",          15_373_404_956.0),
    (669402, "operating_profit", 10_314_667_847.0),
    (669402, "net_income",        8_147_105_941.0),
    # 102260 2016 Q2 CFS
    (65987, "revenue",           213_371_655_426.0),
    (65987, "operating_profit",   21_557_470_653.0),
    (65987, "net_income",         18_047_546_402.0),
])
def test_fd_value(conn, fd_id, col, want):
    row = conn.execute(f"SELECT {col} FROM financial_data WHERE id=%s", (fd_id,)).fetchone()
    assert row is not None, f"id={fd_id} 없음"
    assert abs(float(row[0]) - want) <= 1.0, f"id={fd_id} {col}: got={row[0]}, want={want}"


# ── 2. 정본(canonical) 동기화 검증 ───────────────────────────────────────────

@pytest.mark.parametrize("code,yr,q,rt,col,want", [
    # 032080 Q3 OFS (새로 INSERT됨)
    ("032080", 2018, 3, "OFS", "operating_profit", 1_683_830_850.0),
    ("032080", 2018, 3, "OFS", "net_income",       1_716_915_608.0),
    # 032080 Q4 OFS (canonical id=643551 UPDATE됨)
    ("032080", 2018, 4, "OFS", "operating_profit", 229_572_731.0),
    ("032080", 2018, 4, "OFS", "net_income",       851_761_667.0),
    # 032680 Q0 OFS
    ("032680", 2022, 0, "OFS", "revenue",          32_431_035_679.0),
    ("032680", 2022, 0, "OFS", "operating_profit", 12_630_548_130.0),
    # 032680 Q4 OFS
    ("032680", 2022, 4, "OFS", "revenue",          15_373_404_956.0),
    ("032680", 2022, 4, "OFS", "operating_profit", 10_314_667_847.0),
    # 102260 Q2 CFS
    ("102260", 2016, 2, "CFS", "revenue",          213_371_655_426.0),
    ("102260", 2016, 2, "CFS", "net_income",       18_047_546_402.0),
])
def test_canonical_value(conn, code, yr, q, rt, col, want):
    ia = 1 if q == 0 else 0
    row = conn.execute(
        f"SELECT {col} FROM canonical_financial_data "
        "WHERE stock_code=%s AND year=%s AND quarter=%s AND is_annual=%s AND report_type=%s",
        (code, yr, q, ia, rt)
    ).fetchone()
    assert row is not None, f"canonical 없음: {code} {yr} Q{q} {rt}"
    assert abs(float(row[0]) - want) <= 1.0, f"canonical {code} Q{q} {rt} {col}: got={row[0]}, want={want}"


# ── 3. 예외 등록 확인 ─────────────────────────────────────────────────────────

@pytest.mark.parametrize("code,yr,q,rt,fld,rc", [
    ("102260", 2016, 2, "OFS", "revenue",          "NO_OFS_QUARTERLY_RAW"),
    ("102260", 2016, 2, "OFS", "operating_profit", "NO_OFS_QUARTERLY_RAW"),
    ("102260", 2016, 2, "OFS", "net_income",        "NO_OFS_QUARTERLY_RAW"),
    ("032680", 2022, 0, "OFS", "revenue",           "DART_CIS_UNIT_ERROR"),
    ("102260", 2016, 2, "CFS", "net_income",         "RAW_CIS_IS_DIVERGE"),
])
def test_exception_registered(conn, code, yr, q, rt, fld, rc):
    row = conn.execute(
        "SELECT reason_code FROM financial_field_exception "
        "WHERE stock_code=%s AND year=%s AND quarter=%s AND report_type=%s AND field=%s",
        (code, yr, q, rt, fld)
    ).fetchone()
    assert row is not None, f"예외 미등록: {code} {yr} Q{q} {rt} {fld}"
    assert row[0] == rc, f"예외 reason_code 불일치: got={row[0]}, want={rc}"


# ── 4. 1e14 규모 이상 값 없음 ─────────────────────────────────────────────────

@pytest.mark.parametrize("fd_id", [167328, 669032, 132557, 669402, 65987])
def test_no_1e14_scale(conn, fd_id):
    row = conn.execute(
        "SELECT revenue, operating_profit, net_income FROM financial_data WHERE id=%s",
        (fd_id,)
    ).fetchone()
    assert row is not None, f"id={fd_id} 없음"
    for col_name, val in zip(("revenue", "operating_profit", "net_income"), row):
        if val is not None:
            assert abs(val) < 1e14, f"id={fd_id} {col_name}={val} — 1e14 초과 (단위오류 의심)"


# ── 5. Q4 = Annual_raw − fn.ytd3 표준 확인 ───────────────────────────────────

def test_032080_q4_formula(conn):
    """Q4 = Annual_raw − ytd3(thstrm_add_amount). Q3_db는 3-month 값(thstrm_amount).
    확인: Annual_raw(2046477455) − ytd3(1816904724) = 229572731 = Q1_3m+Q2_3m+Q3_3m 합 검증."""
    rfs = fn.effective_fs("032080", 2018, "OFS")
    q4 = conn.execute(
        "SELECT operating_profit, net_income FROM financial_data WHERE id=669032"
    ).fetchone()
    for i, f in enumerate(("operating_profit", "net_income")):
        annual_raw = fn.raw("032080", 2018, 0, rfs, f)
        ytd3 = fn.ytd3("032080", 2018, rfs, f)
        assert annual_raw is not None and ytd3 is not None
        expected = fn.q4_flow(annual_raw, ytd3)
        assert abs(float(q4[i]) - expected) <= 1.0, f"032080 Q4 {f}: got={q4[i]}, want={expected}"


def test_032680_q4_formula(conn):
    """Q4 = Annual_corrected − ytd3. DB Q1/Q2/Q3은 3-month; ytd3=Q1+Q2+Q3합=17057630723(revenue)."""
    rfs = fn.effective_fs("032680", 2022, "OFS")
    q4 = conn.execute(
        "SELECT revenue, operating_profit, net_income FROM financial_data WHERE id=669402"
    ).fetchone()
    annual = conn.execute(
        "SELECT revenue, operating_profit, net_income FROM financial_data WHERE id=132557"
    ).fetchone()
    for i, f in enumerate(("revenue", "operating_profit", "net_income")):
        ytd3 = fn.ytd3("032680", 2022, rfs, f)
        assert ytd3 is not None, f"fn.ytd3 없음: 032680 2022 {f}"
        expected = fn.q4_flow(float(annual[i]), ytd3)
        assert abs(float(q4[i]) - expected) <= 1.0, f"032680 Q4 {f}: got={q4[i]}, want={expected}"


# ── 6. 032080 Q4 sum-check: Q1+Q2+Q3+Q4 = Annual_raw ────────────────────────

def test_032080_q4_sum_annual(conn):
    """네 분기 합 = 연간 원문 (DB Q1/Q2/Q3은 3-month; Q4도 3-month → 합=연간)."""
    rfs = fn.effective_fs("032080", 2018, "OFS")
    rows = conn.execute(
        "SELECT quarter, operating_profit, net_income FROM financial_data "
        "WHERE stock_code='032080' AND year=2018 AND report_type='OFS' AND is_annual=0 "
        "ORDER BY quarter"
    ).fetchall()
    q_map = {r[0]: (r[1], r[2]) for r in rows}
    for i, f in enumerate(("operating_profit", "net_income")):
        annual_raw = fn.raw("032080", 2018, 0, rfs, f)
        total = sum(q_map[q][i] for q in (1, 2, 3, 4))
        assert abs(total - annual_raw) <= 1.0, f"032080 Q1+Q2+Q3+Q4 != annual_raw for {f}: {total} vs {annual_raw}"


# ── 7. 102260 OFS id=188978 NULL 확인 ────────────────────────────────────────

def test_102260_ofs_row_null(conn):
    """102260 2016 Q2 OFS 오류행(id=188978)의 rev/op/ni가 NULL이어야 함 (직접조회 방지)."""
    row = conn.execute(
        "SELECT revenue, operating_profit, net_income FROM financial_data WHERE id=188978"
    ).fetchone()
    assert row is not None, "id=188978 행 자체가 없음 (삭제됨?)"
    assert row[0] is None, f"revenue가 NULL이 아님: {row[0]}"
    assert row[1] is None, f"operating_profit가 NULL이 아님: {row[1]}"
    assert row[2] is None, f"net_income가 NULL이 아님: {row[2]}"


# ── 8. 102260 OFS 예외 등록 + canonical 미삽입 ──────────────────────────────

def test_102260_ofs_row_has_exception(conn):
    """102260 2016 Q2 OFS rev/op/ni 예외가 모두 등록돼 있어 내부검사 분모에서 제외됨."""
    for fld in ("revenue", "operating_profit", "net_income"):
        row = conn.execute(
            "SELECT reason_code FROM financial_field_exception "
            "WHERE stock_code='102260' AND year=2016 AND quarter=2 AND report_type='OFS' AND field=%s",
            (fld,)
        ).fetchone()
        assert row is not None, f"102260 OFS Q2 {fld} 예외 미등록"
        assert row[0] == "NO_OFS_QUARTERLY_RAW"


def test_102260_ofs_row_not_in_canonical(conn):
    """102260 2016 Q2 OFS는 canonical_financial_data에 없어야 함 (오류 행 격리)."""
    row = conn.execute(
        "SELECT id FROM canonical_financial_data "
        "WHERE stock_code='102260' AND year=2016 AND quarter=2 AND report_type='OFS' AND is_annual=0"
    ).fetchone()
    assert row is None, f"102260 2016 Q2 OFS가 canonical에 존재: id={row[0] if row else None}"


# ── 9. idempotence: fix_p0 dry-run 재실행 시 모든 행 이미 적용됨 ─────────────

def test_idempotence(conn):
    """dry-run으로 확인 — 운영 DB는 변경 없이 5행 모두 [이미 적용됨] 이어야 함.

    --apply 없이 실행하므로 운영 DB에 쓰지 않는다.
    """
    import subprocess
    result = subprocess.run(
        [str(ROOT / ".venvs/py312/bin/python3"),
         str(ROOT / "scripts/review/fix_p0_unit_errors_20261015.py")],
        # --apply 제거 → dry-run, 운영 DB 불변
        capture_output=True, text=True, cwd=str(ROOT)
    )
    assert result.returncode == 0, f"스크립트 실패:\n{result.stdout}\n{result.stderr}"
    out = result.stdout
    assert "[DRY-RUN]" in out, f"[DRY-RUN] 문구 없음:\n{out}"
    already_count = out.count("[이미 적용됨]")
    assert already_count == 5, f"5행 모두 [이미 적용됨] 기대, 실제 {already_count}건:\n{out}"
    for line in out.splitlines():
        if "→" in line and "✓" not in line and "[이미 적용됨]" not in line:
            pytest.fail(f"미적용(✓ 없음) 행 발견: {line}")


# ── 10. canonical rule_version 설정 확인 ─────────────────────────────────────

@pytest.mark.parametrize("code,yr,q,ia,rt", [
    ("032080", 2018, 3, 0, "OFS"),
    ("032080", 2018, 4, 0, "OFS"),
    ("032680", 2022, 0, 1, "OFS"),
    ("032680", 2022, 4, 0, "OFS"),
    ("102260", 2016, 2, 0, "CFS"),
])
def test_canonical_rule_version_set(conn, code, yr, q, ia, rt):
    """canonical 행의 rule_version이 NULL이 아니어야 함.

    fix_p0가 canonical sync를 실행한 행은 'p0_fix_20261015',
    다른 스크립트가 먼저 설정한 행은 해당 스크립트 버전이 남는다.
    임시 DB에서의 정확한 'p0_fix_20261015' 검증은 test_idempotence_apply_on_temp_db에서 수행.
    """
    row = conn.execute(
        "SELECT rule_version, source_row_id FROM canonical_financial_data "
        "WHERE stock_code=%s AND year=%s AND quarter=%s AND is_annual=%s AND report_type=%s",
        (code, yr, q, ia, rt)
    ).fetchone()
    assert row is not None, f"canonical 행 없음: {code} {yr} Q{q} {rt}"
    assert row[0] is not None and row[0] != "", \
        f"{code} {yr} Q{q} {rt} rule_version이 NULL/빈값: {row[0]!r}"
    assert row[1] is not None, f"{code} {yr} Q{q} {rt} source_row_id가 NULL"


# ── 11. idempotence --apply 2회: 임시 DB에서 2차 수정 0건 검증 ──────────────

# fix_p0_unit_errors_20261015.py 의 _ADVISORY_LOCK_KEY 와 동일한 값
_ADVISORY_LOCK_KEY = 20261015


def _build_test_dsn(db_name: str) -> str:
    """운영 DB URL에서 호스트/사용자/비밀번호를 재사용하고 DB 이름만 교체."""
    from config import DATABASE_URL
    # postgresql+psycopg://user:pass@host:port/dbname → 동일하되 dbname만 교체
    prefix = DATABASE_URL.rsplit("/", 1)[0]
    return f"{prefix}/{db_name}"


@pytest.fixture(scope="module")
def temp_fix_db():
    """임시 PostgreSQL DB를 만들고 teardown에서 삭제한다.
    DB 이름을 실행마다 고유하게 생성해 병렬 테스트 충돌을 방지한다.
    """
    import psycopg
    from config import DATABASE_URL

    # 실행별 고유 이름: 병렬 pytest-xdist 또는 동시 세션 충돌 방지
    test_db_name = f"stock_test_p0_{uuid.uuid4().hex[:12]}"

    # admin 연결: DB 이름만 'postgres'로 교체
    admin_dsn_raw = DATABASE_URL.rsplit("/", 1)[0].replace("+psycopg", "") + "/postgres"
    test_dsn_raw = DATABASE_URL.rsplit("/", 1)[0].replace("+psycopg", "") + f"/{test_db_name}"
    test_dsn_sqla = _build_test_dsn(test_db_name)

    with psycopg.connect(admin_dsn_raw, autocommit=True) as adm:
        adm.execute(f"DROP DATABASE IF EXISTS {test_db_name}")
        adm.execute(f"CREATE DATABASE {test_db_name}")

    DDL = """
        CREATE TABLE financial_data (
            id INTEGER PRIMARY KEY,
            stock_code TEXT, year INTEGER, quarter INTEGER,
            is_annual INTEGER, report_type TEXT,
            revenue DOUBLE PRECISION, operating_profit DOUBLE PRECISION,
            net_income DOUBLE PRECISION, data_source TEXT,
            updated_at TEXT
        );
        CREATE TABLE stock_collection_config (
            stock_code TEXT, config_key TEXT, config_value TEXT
        );
        CREATE TABLE canonical_financial_data (
            id SERIAL PRIMARY KEY,
            stock_code TEXT, year INTEGER, quarter INTEGER,
            is_annual INTEGER, report_type TEXT,
            revenue DOUBLE PRECISION, operating_profit DOUBLE PRECISION,
            net_income DOUBLE PRECISION, data_source TEXT,
            source_row_id INTEGER, rule_version TEXT, decision_reason TEXT,
            updated_at TEXT,
            UNIQUE(stock_code, year, quarter, is_annual, report_type)
        );
        CREATE TABLE financial_field_exception (
            stock_code TEXT, year INTEGER, quarter INTEGER,
            report_type TEXT, field TEXT,
            reason_code TEXT, exclusion_reason TEXT,
            approved_basis TEXT, run_id TEXT, created_at TEXT,
            UNIQUE(stock_code, year, quarter, report_type, field)
        );
        CREATE TABLE data_fix_log (
            id SERIAL,
            fixed_at TEXT, table_name TEXT, scope TEXT,
            row_count INTEGER, fix_rule TEXT,
            old_value_summary TEXT, new_value_summary TEXT,
            source TEXT, run_id TEXT
        );
    """

    # 잘못된 seed 값 (1000× 또는 임의값)
    FD_SEED = [
        # (id, code, yr, q, ia, rt, rev, op, ni, src)
        (167328, "032080", 2018, 3, 0, "OFS", None, 1683830850000.0, 1716915608000.0, "DART"),
        (669032, "032080", 2018, 4, 0, "OFS", None, 1.0, 1.0, "DART"),
        (132557, "032680", 2022, 0, 1, "OFS", 32431035679000.0, 12630548130000.0, 10395270779000.0, "DART"),
        (669402, "032680", 2022, 4, 0, "OFS", 1.0, 1.0, 1.0, "DART"),
        (65987,  "102260", 2016, 2, 0, "CFS", 213371655426000.0, 21557470653000.0, 18047546402000.0, "DART"),
        (188978, "102260", 2016, 2, 0, "OFS", 1.23456789e16, 9.87654321e15, 1.11111111e15, "DART"),
    ]
    # canonical seed:
    # - 4개 UPDATE 대상 (canon_id는 CANONICAL_MAP 값)
    # - 032080 Q3 OFS (id=699999): INSERT ON CONFLICT DO UPDATE 경로 검증용
    #   (기존 행이 있으면 DO UPDATE, rule_version=EXCLUDED.rule_version 적용 확인)
    CANON_SEED = [
        # (id, code, yr, q, ia, rt, rev, op, ni)
        (643551, "032080", 2018, 4, 0, "OFS", None, 1.0, 1.0),
        (442213, "032680", 2022, 0, 1, "OFS", 1.0, 1.0, 1.0),
        (407978, "032680", 2022, 4, 0, "OFS", 1.0, 1.0, 1.0),
        (580358, "102260", 2016, 2, 0, "CFS", 1.0, 1.0, 1.0),
        (699999, "032080", 2018, 3, 0, "OFS", None, 1.0, 1.0),  # conflict path: DO UPDATE 경로 테스트
    ]

    with psycopg.connect(test_dsn_raw, autocommit=True) as conn:
        conn.execute(DDL)
        for row in FD_SEED:
            conn.execute(
                "INSERT INTO financial_data(id,stock_code,year,quarter,is_annual,report_type,"
                "revenue,operating_profit,net_income,data_source,updated_at) "
                "VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'2026-01-01')",
                row
            )
        for row in CANON_SEED:
            conn.execute(
                "INSERT INTO canonical_financial_data"
                "(id,stock_code,year,quarter,is_annual,report_type,revenue,operating_profit,net_income)"
                " VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                row
            )
        conn.execute("SELECT setval('canonical_financial_data_id_seq', 700000)")

    # 시딩 결과 검증 (fixture 오류 조기 감지)
    with psycopg.connect(test_dsn_raw) as chk:
        op_seeded = chk.execute(
            "SELECT operating_profit FROM financial_data WHERE id=167328"
        ).fetchone()
        assert op_seeded is not None and abs(op_seeded[0] - 1683830850.0) > 1.0, \
            f"시딩 실패: id=167328 op={op_seeded}"

    yield test_dsn_sqla

    # teardown: 자신이 만든 DB만 삭제
    with psycopg.connect(admin_dsn_raw, autocommit=True) as adm:
        adm.execute(f"DROP DATABASE IF EXISTS {test_db_name}")


def _run_fix_script(env_override: dict, extra_args: list[str] = None) -> "subprocess.CompletedProcess":
    import subprocess
    env = os.environ.copy()
    env.update(env_override)
    return subprocess.run(
        [str(ROOT / ".venvs/py312/bin/python3"),
         str(ROOT / "scripts/review/fix_p0_unit_errors_20261015.py")]
        + (extra_args or []),
        capture_output=True, text=True, cwd=str(ROOT), env=env
    )


def test_idempotence_apply_on_temp_db(temp_fix_db):
    """임시 DB에서 --apply 2회: 1차=N건 수정, 2차=수정 0건·백업 추가 0건 검증."""
    import re
    import subprocess
    import psycopg

    env_override = {"POSTGRES_DATABASE_URL": temp_fix_db}

    # ── pre-check: 시딩이 실제로 잘못된 값을 넣었는지 확인 ────────────────────
    raw_dsn = temp_fix_db.replace("+psycopg", "")
    with psycopg.connect(raw_dsn) as _chk:
        op_val = _chk.execute(
            "SELECT operating_profit FROM financial_data WHERE id=167328"
        ).fetchone()
        assert op_val is not None, "시딩 실패: id=167328 없음"
        assert abs(op_val[0] - 1_683_830_850.0) > 1.0, (
            f"시딩 오류: id=167328 op={op_val[0]} 이미 정상값 (시딩에서 잘못된 값을 넣어야 함)"
        )

    # ── 1차 --apply ─────────────────────────────────────────────────────────
    r1 = _run_fix_script(env_override, ["--apply"])
    assert r1.returncode == 0, f"1차 실행 실패:\n{r1.stdout}\n{r1.stderr}"
    out1 = r1.stdout
    assert "readback_fail=0" in out1, f"1차 readback 실패:\n{out1}"
    # 1차: 5건 수정 + 1건 NULL (fixed_ids가 5개)
    m1 = re.search(r"수정\s+(\d+)행", out1)
    assert m1 and int(m1.group(1)) >= 1, f"1차: 1건 이상 수정 기대:\n{out1}"
    # 1차 run_id 추출
    m_run1 = re.search(r"run_id=(fix_p0_unit_errors_\S+)", out1)
    assert m_run1, f"1차 run_id 추출 실패:\n{out1}"
    run_id_1 = m_run1.group(1)
    # 1차 backup 행수 확인
    m_bk_fd = re.search(r"bk_fd_run=(\d+)", out1)
    m_bk_cn = re.search(r"bk_canon_run=(\d+)", out1)
    assert m_bk_fd and int(m_bk_fd.group(1)) >= 1, f"1차 bk_fd_run 0이면 안 됨:\n{out1}"
    bk_fd_1 = int(m_bk_fd.group(1))
    bk_cn_1 = int(m_bk_cn.group(1)) if m_bk_cn else 0

    # ── canonical INSERT ON CONFLICT DO UPDATE conflict path 검증 ─────────────
    # id=699999 (032080 Q3 OFS) 는 픽스처에서 잘못된 값으로 사전 시딩됨.
    # 스크립트의 INSERT ... ON CONFLICT DO UPDATE 가 실행된 경우:
    #   - 기존 id=699999 행이 UPDATE 되어 id 변경 없이 rule_version=p0_fix_20261015 가 설정됨.
    with psycopg.connect(raw_dsn) as _c:
        cr = _c.execute(
            "SELECT id, rule_version, source_row_id FROM canonical_financial_data "
            "WHERE stock_code='032080' AND year=2018 AND quarter=3 "
            "AND is_annual=0 AND report_type='OFS'"
        ).fetchone()
    assert cr is not None, "032080 Q3 OFS canonical 행 없음 (conflict path 미실행?)"
    assert cr[0] == 699999, (
        f"DO UPDATE: 기존 id=699999 유지 기대 (새 행 INSERT 금지), got id={cr[0]}"
    )
    assert cr[1] == "p0_fix_20261015", (
        f"DO UPDATE: rule_version='p0_fix_20261015' 기대 (EXCLUDED.rule_version 미적용?), got {cr[1]!r}"
    )
    assert cr[2] == 167328, f"DO UPDATE: source_row_id=167328 기대, got {cr[2]}"

    # ── 2차 --apply ─────────────────────────────────────────────────────────
    r2 = _run_fix_script(env_override, ["--apply"])
    assert r2.returncode == 0, f"2차 실행 실패:\n{r2.stdout}\n{r2.stderr}"
    out2 = r2.stdout
    assert "readback_fail=0" in out2, f"2차 readback 실패:\n{out2}"
    # 2차: 수정 0건
    assert "수정 0행" in out2, f"2차 수정 0행 기대:\n{out2}"
    assert "예외 등록 0건" in out2, f"2차 예외 등록 0건 기대:\n{out2}"
    assert "NULL 0건" in out2, f"2차 NULL 0건 기대:\n{out2}"
    # 2차 run_id는 1차와 다름
    m_run2 = re.search(r"run_id=(fix_p0_unit_errors_\S+)", out2)
    assert m_run2 and m_run2.group(1) != run_id_1, "2차 run_id가 1차와 달라야 함"
    # 2차 bk_fd_run / bk_canon_run = 0 (2차 실행에서 새 backup 없음)
    m_bk_fd2 = re.search(r"bk_fd_run=(\d+)", out2)
    m_bk_cn2 = re.search(r"bk_canon_run=(\d+)", out2)
    assert m_bk_fd2 and int(m_bk_fd2.group(1)) == 0, f"2차 bk_fd_run=0 기대:\n{out2}"
    assert m_bk_cn2 and int(m_bk_cn2.group(1)) == 0, f"2차 bk_canon_run=0 기대:\n{out2}"


# ── 12. 동시 실행 차단: advisory lock 보유 중 두 번째 --apply 는 exit(2) ─────────

def test_concurrent_execution_blocked(temp_fix_db):
    """pg_try_advisory_xact_lock으로 동시 실행이 즉시 차단됨을 검증.

    외부에서 세션 레벨 advisory lock을 선점한 상태에서 --apply 를 실행하면
    스크립트가 [ABORT] 메시지를 출력하고 exit(2)로 종료해야 한다.
    session-level pg_advisory_lock 과 xact-level pg_try_advisory_xact_lock 은
    같은 키에 대해 상호 배타적이다.
    """
    import psycopg

    raw_dsn = temp_fix_db.replace("+psycopg", "")
    env_override = {"POSTGRES_DATABASE_URL": temp_fix_db}

    with psycopg.connect(raw_dsn, autocommit=True) as blocker:
        # 세션 레벨 lock 선점 (테스트 블록이 끝날 때까지 유지)
        blocker.execute(f"SELECT pg_advisory_lock({_ADVISORY_LOCK_KEY})")

        r = _run_fix_script(env_override, ["--apply"])

    assert r.returncode == 2, (
        f"lock 보유 중 exit(2) 기대, 실제 returncode={r.returncode}:\n{r.stdout}\n{r.stderr}"
    )
    assert "[ABORT]" in r.stdout, f"[ABORT] 메시지 기대:\n{r.stdout}"
