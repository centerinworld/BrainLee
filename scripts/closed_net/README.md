# Closed-network delta

On the open side, run `python scripts/closed_net/export_delta.py --out OUT --since-watermark STATE/watermark` and transfer the resulting bundle and watermark. On the closed side, verify with `python scripts/closed_net/import_delta.py --bundle BUNDLE`; the default is dry-run. The owner may explicitly run `--apply` after review; it is one transaction and rejects replay, gaps, and tampering.

Scheduler-independent example:

`17 2 * * * cd /opt/stock_dashboard && /opt/venv/bin/python scripts/closed_net/export_delta.py --out /var/lib/stock/deltas --since-watermark /var/lib/stock/deltas/state/watermark`

NEWSMAIL1: configure `NEWS_MAIL_TO` (comma-separated), `NEWS_MAIL_FROM`, `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_STARTTLS`, and optional `NEWS_MAIL_MAX_MB` (default 20). Run `python scripts/closed_net/send_daily_bundle.py --out OUT --since-watermark OUT/state/watermark --send` on weekdays at 07:00 KST. It sends no weekend mail; Monday naturally includes the weekend because the watermark advances only after successful SMTP. Missing settings or send failure leave the watermark unchanged. Split attachments are byte parts named `bundle-partNofM.tar`; on closed side run `python scripts/closed_net/reassemble_bundle.py PARTS_DIR bundle.tar`, then import the reconstructed TAR after extracting it.

The first load is an initial bulk upload by the operator. Daily mail is delta only. If a TAR exceeds `NEWS_MAIL_MAX_MB`, `send_daily_bundle.py` splits the TAR into byte parts (`bundle-partNofM.tar`) for reassembly.

운영 메모: 매일 열린망에서 메일용 TAR를 만들고(`export_delta.py`), 승인된 메일 첨부 TAR를 폐쇄망에 업로드합니다. 폐쇄망에서는 먼저 dry-run으로 검증한 뒤 소유자가 `--apply`를 실행합니다. 재전송·워터마크 공백·해시 오류는 중단 사유입니다.
