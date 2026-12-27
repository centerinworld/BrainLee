# 데이터 정확도 감시 스케줄 연결 초안

코드에는 아직 스케줄러를 연결하지 않았다. 다음 백엔드 재시작 때 기존 `가격품질지표일일` 작업의 20:00 실행 직후 아래 호출을 추가한다.

```diff
diff --git a/scheduler.py b/scheduler.py
@@
                 if result.returncode == 0:
                     logger.info("[가격품질지표] 완료: %s", (result.stdout or "")[-800:])
                 else:
                     logger.warning("[가격품질지표] 실패: %s", (result.stderr or "")[-800:])
+                # 20:00 가격·수급·재무·보존성·03:30·KRX raw 통합 감시
+                watch = subprocess.run(
+                    [sys.executable, "scripts/review/monitor_data_quality_daily_20261030.py", "--notify"],
+                    cwd="/Volumes/Realtek_NVME/stock_dashboard/runtime",
+                    capture_output=True, text=True, timeout=300,
+                )
+                logger.info("[데이터정확도감시] %s", (watch.stdout or watch.stderr)[-1200:])
```

알림은 기존 `notifier.send`와 날짜별 dedup key를 사용하며, 22:00~08:00 KST에는 발송하지 않고 `deferred`로 기록한다. 스케줄 연결·재시작은 별도 승인 후 진행한다.
