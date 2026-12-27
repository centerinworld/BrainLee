from pathlib import Path
import re


ROOT = Path(__file__).parents[1]
SQL_PATH = ROOT / "scripts/ops/sql/create_codex_readonly_role.sql"
DOC_PATH = ROOT / "docs/CODEX_READONLY_ROLE.md"


def test_codex_role_sql_is_read_only_and_has_no_password_literal():
    sql = re.sub(r"--[^\n]*", "", SQL_PATH.read_text(encoding="utf-8")).lower()
    assert re.search(r"create\s+role\s+codex_ro", sql)
    for token in ("login", "nosuperuser", "nocreatedb", "nocreaterole", "noinherit"):
        assert re.search(rf"\b{token}\b", sql)
    for phrase in (
        "grant connect on database", "grant usage on schema public",
        "revoke create on schema public from codex_ro",
        "grant select on all tables in schema public", "grant temporary on database",
        "alter default privileges in schema public", "statement_timeout",
    ):
        assert phrase in sql
    assert not re.search(
        r"grant\s+(?:insert|update|delete|truncate|references|trigger)\b", sql
    )
    assert not re.search(r"alter\s+role\s+codex_ro\s+password\b", sql)
    assert not re.search(r"\bpassword\s*=", sql)


def test_psql_meta_commands_use_single_backslash_and_doc_notes_public_create():
    sql_lines = SQL_PATH.read_text(encoding="utf-8").splitlines()
    assert sql_lines.count(r"\gexec") == 2
    assert all(r"\\gexec" not in line for line in sql_lines)
    doc = DOC_PATH.read_text(encoding="utf-8")
    assert r"\password codex_ro" in doc
    assert r"\\password codex_ro" not in doc
    assert "PUBLIC" in doc and "before 15" in doc
