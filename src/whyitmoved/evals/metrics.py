"""Attribution metrics, per case and aggregated.

Market context is excluded from every metric: a market-wide source is never counted, even when
the engine placed it among the possible causes.
"""

from __future__ import annotations

from collections.abc import Collection, Sequence
from dataclasses import dataclass
from typing import Any

from whyitmoved.domain import Attribution, AttributionEntry


@dataclass(frozen=True, slots=True)
class CaseMetrics:
    case_id: str
    detected: bool
    hit_at_1: bool
    hit_at_3: bool
    cause_recall: float
    expected_in_later_coverage: int
    expected_in_unknown_time: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "case_id": self.case_id,
            "detected": self.detected,
            "hit_at_1": self.hit_at_1,
            "hit_at_3": self.hit_at_3,
            "cause_recall": round(self.cause_recall, 4),
            "expected_in_later_coverage": self.expected_in_later_coverage,
            "expected_in_unknown_time": self.expected_in_unknown_time,
        }


def _ids(entries: Sequence[AttributionEntry], market_wide: Collection[str]) -> list[str]:
    return [e.source_id for e in entries if e.source_id not in market_wide]


def case_metrics(
    case_id: str,
    attribution: Attribution | None,
    expected_ids: Collection[str],
    market_wide_ids: Collection[str] = frozenset(),
) -> CaseMetrics:
    """Metrics of one case; ``attribution`` is None when no move was detected."""
    expected = set(expected_ids) - set(market_wide_ids)
    if attribution is None or not expected:
        return CaseMetrics(case_id, attribution is not None, False, False, 0.0, 0, 0)
    causes = _ids(attribution.possible_causes, market_wide_ids)
    return CaseMetrics(
        case_id=case_id,
        detected=True,
        hit_at_1=bool(expected & set(causes[:1])),
        hit_at_3=bool(expected & set(causes[:3])),
        cause_recall=len(expected & set(causes)) / len(expected),
        expected_in_later_coverage=len(
            expected & set(_ids(attribution.later_coverage, market_wide_ids))
        ),
        expected_in_unknown_time=len(
            expected & set(_ids(attribution.unknown_time, market_wide_ids))
        ),
    )


def aggregate(results: Sequence[CaseMetrics]) -> dict[str, Any]:
    """Aggregates over all cases. Rates use every case as denominator, so a case with no
    detected move counts as a miss."""
    n = len(results)

    def rate(count: float) -> float:
        return round(count / n, 4) if n else 0.0

    return {
        "cases": n,
        "detected": sum(r.detected for r in results),
        "detection_recall": rate(sum(r.detected for r in results)),
        "hit_at_1": rate(sum(r.hit_at_1 for r in results)),
        "hit_at_3": rate(sum(r.hit_at_3 for r in results)),
        "cause_recall": rate(sum(r.cause_recall for r in results)),
        "expected_in_later_coverage": sum(r.expected_in_later_coverage for r in results),
        "expected_in_unknown_time": sum(r.expected_in_unknown_time for r in results),
    }
