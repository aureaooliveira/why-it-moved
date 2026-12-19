"""Run every case and build the report (JSON) and the readable summary."""

from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path
from typing import Any

from whyitmoved.evals.cases import EvalCase
from whyitmoved.evals.metrics import CaseMetrics, aggregate, case_metrics
from whyitmoved.evals.replay import replay_case
from whyitmoved.settings import AttributionSettings, DetectorSettings

METHOD = "rules"


def run_eval(
    cases: list[EvalCase], detector: DetectorSettings, attribution: AttributionSettings
) -> dict[str, Any]:
    """Replay every case and return the report; the same input gives the same report."""
    results: list[CaseMetrics] = []
    for case in cases:
        replay = replay_case(case, detector, attribution)
        market_wide = {s.id for s in case.sources if s.market_wide}
        results.append(
            case_metrics(case.id, replay.attribution, case.cause_source_ids, market_wide)
        )
    return {
        "method": METHOD,
        "settings": {"detector": asdict(detector), "attribution": asdict(attribution)},
        "cases": [r.to_dict() for r in results],
        "aggregate": aggregate(results),
    }


def write_report(report: dict[str, Any], path: Path) -> None:
    path.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def format_summary(report: dict[str, Any]) -> str:
    """A readable table of the per-case results and the aggregates."""
    header = (
        f"{'case':<24}{'detected':>9}{'hit@1':>7}{'hit@3':>7}"
        f"{'recall':>8}{'later':>7}{'unknown':>9}"
    )
    lines = [f"method: {report['method']}", header, "-" * len(header)]
    for r in report["cases"]:
        lines.append(
            f"{r['case_id']:<24}{_yn(r['detected']):>9}{_yn(r['hit_at_1']):>7}"
            f"{_yn(r['hit_at_3']):>7}{r['cause_recall']:>8.2f}"
            f"{r['expected_in_later_coverage']:>7}{r['expected_in_unknown_time']:>9}"
        )
    a = report["aggregate"]
    lines += [
        "-" * len(header),
        f"cases: {a['cases']}  detection recall: {a['detection_recall']:.2f}  "
        f"hit@1: {a['hit_at_1']:.2f}  hit@3: {a['hit_at_3']:.2f}  "
        f"cause recall: {a['cause_recall']:.2f}",
        f"expected sources in later coverage: {a['expected_in_later_coverage']}  "
        f"in unknown time: {a['expected_in_unknown_time']}",
    ]
    return "\n".join(lines)


def _yn(value: bool) -> str:
    return "yes" if value else "no"
