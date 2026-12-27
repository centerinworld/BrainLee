"""2026-11-21: 시스템 지도·체리형부 노트 조회는 인증 없이, 쓰기·내보내기·토큰류·내 투자는 계속 보호."""
import security_gate as sg


def test_sysmap_and_cherry_notes_reads_are_public():
    assert sg.access_level("GET", "/api/sysmap/overview") == "public"
    assert sg.access_level("GET", "/api/cherry-notes/list") == "public"


def test_sensitive_paths_stay_protected():
    assert sg.access_level("POST", "/api/telegram/channels") == "owner"          # 채널 추가(쓰기)
    assert sg.access_level("DELETE", "/api/cherry-notes/1") == "owner"           # 쓰기는 그대로
    assert sg.access_level("GET", "/api/anything/export") == "owner"
    assert sg.access_level("GET", "/api/some/tokens") == "owner"
    assert sg.access_level("GET", "/api/portfolio") == "viewer"                  # 내 투자
    assert sg.access_level("GET", "/api/kis-trading/cash-ledger") == "viewer"
