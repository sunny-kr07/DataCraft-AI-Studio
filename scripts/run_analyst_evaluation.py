#!/usr/bin/env python3
"""Run offline Analyst-routing and SQL-safety checks on synthetic data."""

from __future__ import annotations

import json

from app.evaluation import run_evaluation


def main() -> int:
    report = run_evaluation()
    print(json.dumps(report.to_dict(), indent=2, sort_keys=True))
    return 0 if (
        report.tool_exact_matches == report.tool_cases
        and report.ambiguous_refusals == report.ambiguous_cases
        and report.sql_safety_checks_passed
    ) else 1


if __name__ == "__main__":
    raise SystemExit(main())
