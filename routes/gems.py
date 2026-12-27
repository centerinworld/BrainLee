"""Read-only API for the Gemini Gems daily learning feed."""

from datetime import date

from fastapi import APIRouter, Query

from db_compat import connect_primary_db

MIN_REPORT_CHARS = 1500


def _quality_status(status, report_text):
    if status == "done" and len((report_text or "").strip()) < MIN_REPORT_CHARS:
        return "failed", "report_too_short"
    if status == "done" and sum(1 for m in ("핵심 요약", "가설 검증", "시나리오", "출처 목록") if m in (report_text or "")) < 2:
        return "failed", "report_not_final"  # research-progress panel, not the finished report
    return status, None


router = APIRouter()

from routes.gems_dossier import router as dossier_router

router.include_router(dossier_router)


@router.get("/research")
def get_topic_research(limit: int = Query(20, ge=1, le=100), topic: str = Query("all")):
    """Return cumulative multi-analyst topic research documents."""
    conn = connect_primary_db(timeout=15)
    try:
        where = ""
        args: list[object] = []
        if topic != "all":
            where = "WHERE r.topic_key = ?"
            args.append(topic)
        rows = conn.execute(
            """SELECT r.id, r.topic_key, t.label, r.status, r.account, r.source_count, r.source_files,
                      r.report_text, r.chat_url, r.error, r.previous_run_id, r.started_at, r.finished_at,
                      r.prompt_version, r.ledger_json, r.ledger_error
                 FROM gems_topic_research_runs r
                 LEFT JOIN gems_research_topics t ON t.topic_key = r.topic_key """ + where + " ORDER BY r.id DESC LIMIT ?",
            (*args, limit),
        ).fetchall()
    except Exception:
        rows = []
    finally:
        conn.close()
    keys = ("id", "topic_key", "label", "status", "account", "source_count", "source_files",
            "report_text", "chat_url", "error", "previous_run_id", "started_at", "finished_at",
            "prompt_version", "ledger_json", "ledger_error")
    items = []
    for row in rows:
        item = {key: row[index] for index, key in enumerate(keys)}
        item["status"], quality_error = _quality_status(item["status"], item["report_text"])
        if quality_error:
            item["error"] = quality_error
        items.append(item)
    return {"items": items}


@router.get("/daily")
def get_daily_gems(
    limit: int = Query(50, ge=1, le=200),
    status: str = Query("all", pattern="^(all|analyzed|failed|failed_permanent|placeholder|seed_unverified)$"),
    learned_date: str | None = Query(None, alias="date"),
):
    target_date = learned_date or date.today().isoformat()
    conn = connect_primary_db(timeout=15)
    try:
        where = ["learned_date = ?"]
        args: list[object] = [target_date]
        if status != "all":
            where.append("status = ?")
            args.append(status)
        rows = conn.execute(
            """SELECT id, learned_date, target_type, target_name, source_file_name,
                      account_used, key_insights_summary, growth_2026_2027,
                      bull_vs_bear, status, error, learned_at, prompt_version
                 FROM gems_daily_learned_logs
                WHERE """ + " AND ".join(where) + " ORDER BY id DESC LIMIT ?",
            (*args, limit),
        ).fetchall()
        summary = conn.execute(
            """SELECT COUNT(*),
                 SUM(CASE WHEN status='analyzed' THEN 1 ELSE 0 END),
                 SUM(CASE WHEN status IN ('failed','failed_permanent') THEN 1 ELSE 0 END),
                 SUM(CASE WHEN status='placeholder' THEN 1 ELSE 0 END), MAX(learned_at)
               FROM gems_daily_learned_logs WHERE learned_date=?""",
            (target_date,),
        ).fetchone()
    finally:
        conn.close()

    keys = ("id", "learned_date", "target_type", "target_name", "source_file_name",
            "account_used", "key_insights_summary", "growth_2026_2027", "bull_vs_bear",
            "status", "error", "learned_at", "prompt_version")
    return {
        "date": target_date,
        "summary": {
            "total": int(summary[0] or 0), "analyzed": int(summary[1] or 0),
            "failed": int(summary[2] or 0), "placeholder": int(summary[3] or 0),
            "latest_at": summary[4],
        },
        "items": [{key: row[index] for index, key in enumerate(keys)} for row in rows],
    }

