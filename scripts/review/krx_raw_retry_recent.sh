#!/bin/zsh
# 22:00 KRX raw 재시도: 최근 7영업일 중 빈/누락 원본만 재조회한다.
# 빈 응답은 fetch_krx_openapi_20261005.py 계약에 따라 저장하지 않는다.
cd /Volumes/Realtek_NVME/stock_dashboard/runtime || exit 1
export PYTHONPATH=runtime_pg_bootstrap:.
exec venv/bin/python scripts/review/fetch_krx_openapi_20261005.py \
  --kind stock --raw-only --recent-raw-days 7 --max-calls 14
