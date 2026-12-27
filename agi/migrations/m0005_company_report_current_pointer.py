"""migration 0005 — `company_report_sections.is_current` 포인터
(2026-10-21 외부 검토 반영: A→B→A 복귀 후 `get_current_report()`가 여전히 B를 보여주는 문제).

왜 필요한가
-----------
`company_report_sections`는 "현재" 섹션을 별도 포인터 없이 `(stock_code, section_key)`별
**가장 큰 `revision_no`**로 정의했다(migration 0003 설계 — 포인터 갱신 레이스를 없애려고).
이 정의는 콘텐츠가 **단조롭게만 바뀐다**고 가정한다 — 그런데 실측(298380 에이비엘바이오
`header`, 2026-10-21)에서 PER/PBR 같은 매일 바뀌는 값이 며칠 전 값으로 **그대로 되돌아오는**
일이 실제로 생겼다. 되돌아온 콘텐츠는 과거 revision과 해시가 같아서(`UNIQUE(stock_code,
section_key, content_hash)`) 새 행을 만들 수 없다 — 그래서 revision_no 가 가장 큰 행(B, 실제로는
더 과거 상태)이 계속 "현재"로 보이고, 실제로 지금 관측된 값(A)이 화면에 반영되지 않는다.

AGI-01(`research_documents.current_revision_no`/`current_revision_hash`)이 이미 쓰는
패턴과 같다 — "가장 최근 insert된 행"이 아니라 "지금 관측된 상태를 가리키는 포인터"를
따로 둬야 A→B→A 에서도 포인터가 다시 A로 돌아갈 수 있다. `company_reports`는 섹션별이
아니라 종목별 1행이라 거기에 포인터를 못 두므로, `company_report_sections` 행 자체에
`is_current` 플래그를 둔다(앱이 `(stock_code, section_key)`당 정확히 1행만 true로 유지 —
단일 쓰기 경로(`generate_and_store_report()`)만 쓰므로 동시쓰기 레이스가 없다).

설계 규칙(m0001~m0004 와 동일 — 계약 AGI-01 §11)
-----------------------------------------
* up/down 을 같은 단위로 제출. down 은 이 migration 이 추가한 컬럼만 지운다(테이블·행 삭제 없음).
* 멱등: `ADD COLUMN IF NOT EXISTS`, 원장 checksum 으로 드리프트 거부.
* 백필 1회성: 기존 행은 `(stock_code, section_key)`별 `MAX(revision_no)`를 `is_current=true`로
  채운다(이 migration 적용 시점까지의 동작과 동일한 결과 — 되돌림이 있었던 섹션은 다음
  `generate_and_store_report()` 실행이 알아서 올바른 포인터로 고친다. migration 자체는
  "그 되돌림이 있었는지"를 판단하지 않는다).
"""

from __future__ import annotations

import hashlib

from agi.db import quote_schema

VERSION = "0005_company_report_current_pointer"
NAME = "company_report_sections: is_current 포인터"
DESCRIPTION = (
    "A→B→A 콘텐츠 복귀에도 '현재' 섹션이 실제 관측값을 가리키도록 전용 포인터 컬럼을 "
    "추가한다. 백필은 1회성(MAX(revision_no) = is_current)."
)

TABLES = ("company_report_sections",)

_ALTER_STATEMENTS = (
    "ALTER TABLE {p}.company_report_sections "
    "ADD COLUMN IF NOT EXISTS is_current BOOLEAN NOT NULL DEFAULT false",
    # 1회성 백필 — (stock_code, section_key)별 가장 큰 revision_no를 현재로 표시한다.
    "UPDATE {p}.company_report_sections s SET is_current = true "
    "WHERE s.revision_no = ("
    "  SELECT MAX(s2.revision_no) FROM {p}.company_report_sections s2 "
    "  WHERE s2.stock_code = s.stock_code AND s2.section_key = s.section_key"
    ")",
)

_DOWN_STATEMENTS = (
    "ALTER TABLE {p}.company_report_sections DROP COLUMN IF EXISTS is_current",
)


def up_statements(schema: str | None = None) -> list[str]:
    prefix = quote_schema(schema)
    return [statement.format(p=prefix) for statement in _ALTER_STATEMENTS]


def down_statements(schema: str | None = None) -> list[str]:
    prefix = quote_schema(schema)
    statements = [statement.format(p=prefix) for statement in _DOWN_STATEMENTS]
    statements.append(f"DELETE FROM {prefix}.agi_schema_migrations WHERE version = '{VERSION}'")
    return statements


def checksum(schema: str | None = None) -> str:
    payload = "\n--\n".join(up_statements(None))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


class MigrationSpec:
    __slots__ = ("version", "name", "description", "tables")

    def __init__(self, version: str, name: str, description: str, tables: tuple[str, ...]) -> None:
        self.version = version
        self.name = name
        self.description = description
        self.tables = tables

    def up(self, schema: str | None = None) -> list[str]:
        return up_statements(schema)

    def down(self, schema: str | None = None) -> list[str]:
        return down_statements(schema)

    def checksum(self, schema: str | None = None) -> str:
        return checksum(schema)

    def __repr__(self) -> str:  # pragma: no cover - 진단용
        return f"<MigrationSpec {self.version} tables={len(self.tables)}>"


MIGRATION = MigrationSpec(VERSION, NAME, DESCRIPTION, TABLES)
