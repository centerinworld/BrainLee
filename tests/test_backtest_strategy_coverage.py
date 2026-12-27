from __future__ import annotations

import unittest
import pytest
pytest.importorskip("backtest_strategies.rank_accumulation", reason="missing tracked backtest strategy module")

import backtest
from routes.backtest import ALL_STRATEGIES_EX, STRATEGY_RUN_FUNCS


class BacktestStrategyCoverageTest(unittest.TestCase):
    def test_all_strategy_center_strategies_have_rerun_functions(self):
        self.assertEqual(set(ALL_STRATEGIES_EX), set(STRATEGY_RUN_FUNCS))
        # The catalog is intentionally extensible.  Registration equality above
        # is the contract; a hard-coded count became stale when
        # rank_accumulation was added without changing the runner contract.
        self.assertGreaterEqual(len(ALL_STRATEGIES_EX), 27)
        for function_name in STRATEGY_RUN_FUNCS.values():
            self.assertTrue(callable(getattr(backtest, function_name, None)), function_name)


if __name__ == "__main__":
    unittest.main()
