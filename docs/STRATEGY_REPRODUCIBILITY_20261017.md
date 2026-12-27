# 전략 카탈로그 재현성 검증 보고서 (2026-10-17)

고정 기준시각 `data_asof_ts=2026-10-17 09:40:00`과 최신 기간 `2025-06-01~2026-03-31`을 사용해 discoverable 전략 42개를 각각 2회 직렬 실행했다. 각 쌍에서 `run_hash`, 수익률, MDD, 거래 수, 상태가 모두 일치해야 통과로 판정했다.

| 전략 | 결과 | 수익률 | MDD | 거래 | run_hash |
|---|---:|---:|---:|---:|---|
| `aqr_multifactor` | PASS | 1.44% | -19.25% | 26 | `fe0d15dc11fc` |
| `composite` | PASS | 42.27% | 미산출 | 78 | `ffffcdac32f0` |
| `contract_momentum` | PASS | 43.17% | -17.04% | 34 | `c0f134486d14` |
| `deep_recovery` | PASS | -15.68% | 미산출 | 43 | `7f48a7597797` |
| `dual_conviction` | PASS | 40.61% | 미산출 | 23 | `f654acf3dc70` |
| `dual_momentum` | PASS | 52.39% | -17.87% | 51 | `34de92b9dccd` |
| `earnings_conviction` | PASS | 81.78% | 미산출 | 11 | `0eb1dec5e1d1` |
| `earnings_supply_discovery` | PASS | 54.08% | 미산출 | 28 | `ec2a93a8abaf` |
| `extreme_dd_volume` | PASS | -5.58% | 미산출 | 69 | `6337a1d73254` |
| `golden_cross` | PASS | 121.21% | -19.95% | 48 | `02f6230dc60f` |
| `hidden_rev` | PASS | 60.42% | -21.44% | 79 | `4da3a9deda66` |
| `high_profit_compound` | PASS | 8.02% | 미산출 | 13 | `104b1da71146` |
| `low_base_breakout` | PASS | -7.25% | 미산출 | 28 | `f1b89c407a40` |
| `magic_formula` | PASS | 41.67% | -17.20% | 27 | `351f943e824b` |
| `megatrend` | PASS | 34.21% | 미산출 | 63 | `0c42d54076ae` |
| `meta_v2` | PASS | 28.08% | 미산출 | 98 | `ddea8bff64a8` |
| `minervini_sepa_vcp` | PASS | -0.16% | -0.27% | 1 | `2eeed231774e` |
| `minervini_trend_template` | PASS | 51.96% | -10.87% | 100 | `82bd4cb8e7f5` |
| `moonshot_turnaround` | PASS | 2.45% | 미산출 | 45 | `b2c30abcfc3b` |
| `patent_catalyst` | PASS | 57.98% | 미산출 | 16 | `00b7206900d4` |
| `peak_easy` | PASS | 11.25% | 미산출 | 140 | `5bee4e1b2946` |
| `peg` | PASS | -6.06% | -24.12% | 97 | `84192a5dbb4c` |
| `piotroski_value` | PASS | 2.83% | -17.15% | 27 | `993a98facb3f` |
| `recovery` | PASS | -6.47% | 미산출 | 64 | `c5e109432387` |
| `regime_adaptive` | PASS | 11.69% | -8.02% | 66 | `777712f388f9` |
| `se_momentum` | PASS | 79.12% | 미산출 | 193 | `e955ab36574b` |
| `sector` | PASS | 76.27% | 미산출 | 38 | `17d71959e96f` |
| `segment_revenue_divergence` | PASS | -3.64% | 미산출 | 11 | `5ff20b7d1243` |
| `tenbagger_accumulator` | PASS | -1.30% | 미산출 | 42 | `8eb9a50d30af` |
| `tenbagger_pyramid` | PASS | -0.89% | 미산출 | 43 | `8b3623449153` |
| `turnaround` | PASS | 13.81% | 미산출 | 26 | `4b1ba76f0970` |
| `v1` | PASS | 49.14% | -14.60% | 100 | `208460887fde` |
| `v10` | PASS | 53.53% | -16.62% | 198 | `fc3aee96d0ed` |
| `v10_hs` | PASS | 61.75% | -9.56% | 198 | `7bed720d27e2` |
| `v11` | PASS | 41.92% | -8.48% | 80 | `63c0558b0966` |
| `v11_hs` | PASS | 50.15% | -11.33% | 142 | `a503257d11aa` |
| `v12` | PASS | 52.84% | -20.03% | 183 | `01a6de5e74ef` |
| `v1_dart` | PASS | 55.69% | -15.75% | 233 | `00f2b1e4f703` |
| `v2` | PASS | 47.38% | -13.90% | 100 | `cb42c9f05609` |
| `v5` | PASS | 52.04% | -11.32% | 100 | `e0562eb4381c` |
| `v8` | PASS | 31.00% | -10.93% | 72 | `90b7ab4fc28a` |
| `value` | PASS | 3.51% | -22.75% | 100 | `e2729bca57c4` |

## 해석 및 차단

- 이 보고서는 입력 고정성과 실행 재현성만 확인한다. 수익률이 높다고 운영 승격을 의미하지 않는다.
- MDD가 미산출인 전략은 위험지표 승격 게이트를 통과하지 못한다.
- PIT·조정가격 미이관 전략은 재현성이 통과해도 `validated`·`paper`·`operational` 승격을 차단한다.
- 다음 단계는 PIT/조정가격 이관과 60거래일 전진 종이매매이며, 자동 주문은 별도 승인 전까지 금지한다.

## 최신기간 감사 추가 결과

기본 비교기간이 최신 시세를 포함하지 않는 문제를 피하기 위해 `--start-date 2025-10-01 --end-date 2026-10-16`으로 10개 전략을 별도 실행했다. 운영상 잠정가격 정책으로 실제 종료일은 2026-10-15로 자동 보정된다.

| 전략 | 수익률 | MDD | 거래 | 판정 |
|---|---:|---:|---:|---|
| `aqr_multifactor` | +21.63% | -20.25% | 25 | 재현성 통과 |
| `composite` | -23.10% | 미산출 | 142 | 승격 차단 |
| `dual_momentum` | +16.28% | -45.73% | 105 | 위험도 높음 |
| `golden_cross` | +17.05% | -33.26% | 64 | 위험도 높음 |
| `magic_formula` | +12.81% | -20.99% | 38 | 재현성 통과 |
| `minervini_trend_template` | +19.38% | -23.82% | 124 | 재현성 통과 |
| `piotroski_value` | -8.59% | -26.25% | 34 | 성과 미흡 |
| `sector` | +6.80% | 미산출 | 51 | 승격 차단 |
| `v12` | +54.37% | -18.02% | 179 | 추가 검증 필요 |
| `v8` | -6.30% | -24.96% | 111 | 기존 MDD 결함 수정 후 재계산 |

`v8`의 수정 전 MDD는 -99.92%였으나, 거래일 가격 공백을 0원으로 평가하던 결함을 수정한 뒤 -24.96%로 바뀌었다. 수익률은 -6.30%로 동일하므로 MDD만의 계산 오류였음이 확인됐다.
