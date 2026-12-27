#!/usr/bin/env python3
"""개선 요청 게시판 관리 CLI (서버 로컬 전용 — Claude/관리자가 처리 상태를 바꾼다).

  python scripts/ops/feedback_board.py list [--status received|in_progress|done]
  python scripts/ops/feedback_board.py show <id>           # 연락처 포함 전체 내용
  python scripts/ops/feedback_board.py set <id> --status in_progress|done [--note "처리 내용"]

상태: received=접수대기, in_progress=진행중, done=완료. 완료 처리 시 completed_at 이 기록되고 note 는 게시판에 공개된다.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from db_compat import connect_primary_db  # noqa: E402
from routes.feedback_board import STATUS_LABEL, STATUSES, _clean, _ensure_table  # noqa: E402


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    pl = sub.add_parser("list")
    pl.add_argument("--status", choices=STATUSES)
    ps = sub.add_parser("show")
    ps.add_argument("id", type=int)
    pt = sub.add_parser("set")
    pt.add_argument("id", type=int)
    pt.add_argument("--status", choices=STATUSES)
    pt.add_argument("--note")
    args = ap.parse_args(argv)

    conn = connect_primary_db()
    try:
        _ensure_table(conn)
        if args.cmd == "list":
            sql = "SELECT id,status,module,page_label,title,created_at FROM site_feedback"
            params: tuple = ()
            if args.status:
                sql += " WHERE status=?"
                params = (args.status,)
            for r in conn.execute(sql + " ORDER BY created_at DESC LIMIT 100", params).fetchall():
                print(f"#{r[0]:<4} [{STATUS_LABEL.get(r[1], r[1])}] {r[2]}/{r[3] or '-'}  {r[4]}  ({str(r[5])[:16]})")
            conn.rollback()
        elif args.cmd == "show":
            cur = conn.execute("SELECT id,status,module,page_key,page_label,title,body,nickname,contact,resolution,"
                               "created_at,completed_at FROM site_feedback WHERE id=?", (args.id,))
            r = cur.fetchone()
            conn.rollback()
            if not r:
                print("없는 요청입니다.", file=sys.stderr)
                return 1
            for k, v in zip([d[0] for d in cur.description], tuple(r)):
                print(f"{k}: {v}")
        else:
            if args.status is None and args.note is None:
                print("--status 또는 --note 가 필요합니다.", file=sys.stderr)
                return 2
            sets, params = ["updated_at=now()"], []
            if args.status:
                sets.append("status=?"); params.append(args.status)
                sets.append("completed_at=" + ("now()" if args.status == "done" else "NULL"))
            if args.note is not None:
                sets.append("resolution=?"); params.append(_clean(args.note, 3000))
            cur = conn.execute(f"UPDATE site_feedback SET {', '.join(sets)} WHERE id=? RETURNING id", (*params, args.id))
            if not cur.fetchone():
                conn.rollback()
                print("없는 요청입니다.", file=sys.stderr)
                return 1
            conn.commit()
            print(f"#{args.id} 업데이트 완료")
        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
