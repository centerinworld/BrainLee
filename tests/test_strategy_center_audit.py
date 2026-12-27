import unittest

from strategy_center_audit import classify_audit_row, summarize_audit
from strategy_governance import attach_readiness


class StrategyCenterAuditTests(unittest.TestCase):
    def test_cost_incomplete_strategy_cannot_be_execution_ready(self):
        result = attach_readiness(
            "high_profit_compound",
            {
                "verification_status": "forward_validated",
                "tier": "paper_core",
                "metrics": {"risk_metrics_complete": True},
                "reproducibility_status": "passed",
            },
            {str(i): {"total_return_pct": 1, "mdd": -1, "sharpe": 1, "pl_ratio": 1}
             for i in range(6)},
        )
        self.assertEqual(result["readiness_state"], "research")
        self.assertIn("common_cost_model_incomplete", result["promotion_blockers"])
        self.assertFalse(result["auto_trading_allowed"])

    def test_engine_repair_candidate_is_separate_from_weak_strategy(self):
        result = classify_audit_row({
            "strategy": "deep_recovery",
            "market_cap_mode": "current",
            "universe_version": "stock_universe_current",
            "reproducibility_status": "not_checked",
            "average_return_pct": -12,
            "positive_periods": 2,
        })
        self.assertEqual(result["status"], "revalidate_after_repair")

    def test_current_universe_is_methodology_blocker(self):
        result = classify_audit_row({
            "strategy": "high_profit_compound",
            "market_cap_mode": "current",
            "universe_version": "stock_universe_current",
            "reproducibility_status": "passed",
            "average_return_pct": 20,
            "positive_periods": 4,
        })
        self.assertEqual(result["status"], "blocked_by_methodology")
        self.assertIn("PIT", result["reason"])
        self.assertEqual(result["performance"]["status"], "promising")

    def test_clean_weak_strategy_is_not_called_data_bad(self):
        result = classify_audit_row({
            "strategy": "example",
            "market_cap_mode": "pit",
            "universe_version": "security_master_history_v2",
            "reproducibility_status": "passed",
            "average_return_pct": -1.2,
            "positive_periods": 2,
        })
        self.assertEqual(result["status"], "strategy_weak")

    def test_summary_counts(self):
        result = summarize_audit([
            {"strategy": "deep_recovery", "market_cap_mode": "current", "universe_version": "current"},
            {"strategy": "example", "market_cap_mode": "pit", "universe_version": "pit", "reproducibility_status": "passed", "average_return_pct": 5, "positive_periods": 4},
        ])
        self.assertEqual(result["strategy_count"], 2)
        self.assertEqual(result["counts"]["revalidate_after_repair"], 1)
        self.assertEqual(result["promising_but_blocked"], [])


if __name__ == "__main__":
    unittest.main()
