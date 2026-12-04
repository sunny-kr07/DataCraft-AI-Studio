from app.evaluation import run_evaluation


def test_offline_evaluation_meets_expected_quality_checks() -> None:
    report = run_evaluation()

    assert report.tool_cases == report.tool_exact_matches
    assert report.tool_exact_accuracy == 1.0
    assert report.ambiguous_cases == report.ambiguous_refusals
    assert report.ambiguous_refusal_rate == 1.0
    assert report.sql_valid_cases == report.sql_valid_passes
    assert report.sql_blocked_cases == report.sql_blocked_rejections
    assert report.sql_safety_checks_passed
