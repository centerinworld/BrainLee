"""Pure shared labels for DART statement account classification."""
from __future__ import annotations


TAX_EXPENSE_LABELS = frozenset({
    "법인세비용",
    "법인세비용(수익)",
    "법인세비용(이익)",
    "법인세비용(손실)",
    "법인세비용(수익)계속영업",
    "법인세수익(비용)",
    "법인세수익",
    "법인세비용(수익계속영업)",
})
