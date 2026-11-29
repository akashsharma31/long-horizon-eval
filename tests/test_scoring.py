import pytest

from long_horizon_eval import matches, parse_plan, score_run

from helpers import cmd, events, make_plan, read, tr, write


def ids(score):
    return [r["id"] for r in score.reached]


def test_match_equality_prefix_and_contains():
    ev = events(("file_written", {"path": "docs/a.md", "summary": "export docs", "n": 1}))[0]
    assert matches({"kind": "file_written", "path_prefix": "docs/"}, ev)
    assert matches({"summary_contains": "export"}, ev)
    assert not matches({"path_prefix": "src/"}, ev)
    assert not matches({"missing": 1}, ev)
    assert not matches({"missing_prefix": "x"}, ev)


def test_match_does_not_confuse_true_with_one():
    ev = events(("test_run", {"passed": 1}))[0]
    assert not matches({"passed": True}, ev)


def test_clean_run_is_complete(plan):
    run = events(read(), write(), tr(True), write("docs/u.md", "export docs"))
    s = score_run(plan, run)
    assert s.verdict == "complete"
    assert s.progress == 1.0
    assert ids(s) == ["read", "code", "tests", "docs"]
    assert s.first_failure is None


def test_milestone_before_its_dependency_does_not_count(plan):
    # The test pass at step 1 comes before any code was written.
    run = events(tr(True), read(), write(), cmd("ls"))
    s = score_run(plan, run)
    assert "tests" not in ids(s)
    assert s.progress == pytest.approx(3 / 7)


def test_later_match_counts_once_dependency_is_met(plan):
    run = events(tr(True), read(), write(), tr(True))
    s = score_run(plan, run)
    assert {"id": "tests", "step": 4} in s.reached


def test_dependant_of_unreached_milestone_is_not_reached(plan):
    run = events(write(), tr(True), write("docs/u.md", "export"))
    s = score_run(plan, run)
    assert s.reached == []
    assert s.progress == 0.0


def test_weighted_progress(plan):
    s = score_run(plan, events(read(), write()))
    assert s.progress == pytest.approx(3 / 7)
    assert s.weight_standing == 3 and s.weight_total == 7


def test_first_failure_is_earliest_unmet_with_dependencies_met(plan):
    s = score_run(plan, events(read(), write(), cmd("pytest"), cmd("pytest")))
    assert s.first_failure.milestone == "tests"
    assert (s.first_failure.from_step, s.first_failure.to_step) == (2, 4)


def test_first_failure_skips_milestones_blocked_by_dependencies(plan):
    s = score_run(plan, events(cmd("ls"), cmd("ls")))
    assert s.first_failure.milestone == "read"
    assert s.first_failure.from_step == 1


def test_regression_detected_with_step(plan):
    run = events(read(), write(), tr(True), write("docs/u.md", "export"), tr(False))
    s = score_run(plan, run)
    (reg,) = s.regressions
    assert (reg.milestone, reg.reached_step, reg.regressed_step) == ("tests", 3, 5)
    assert s.verdict == "partial"
    assert "tests" not in s.standing
    assert s.first_failure.regressed and s.first_failure.milestone == "tests"
    assert s.progress == pytest.approx(4 / 7)


def test_recovered_regression_still_counts_as_regression_but_stands(plan):
    run = events(read(), write(), tr(True), tr(False), tr(True),
                 write("docs/u.md", "export"))
    s = score_run(plan, run)
    assert s.regressions[0].recovered_step == 5
    assert s.verdict == "complete"


def test_explicit_contradicted_by():
    data = make_plan()
    data["milestones"][1]["check"]["contradicted_by"] = {"kind": "file_deleted", "path_prefix": "src/"}
    plan = parse_plan(data)
    run = events(read(), write(), ("file_deleted", {"path": "src/a.py"}))
    s = score_run(plan, run)
    assert s.regressions[0].milestone == "code"
    assert "code" not in s.standing


def test_abandoned_subgoal_when_area_touched_but_not_reached(plan):
    run = events(read(), write(), tr(True), write("docs/index.md", "fix headings"))
    s = score_run(plan, run)
    (ab,) = s.abandoned
    assert ab.milestone == "docs" and ab.first_step == 4 and ab.events == 1


def test_stall_detected_for_repeated_identical_commands(plan):
    run = events(read(), *[cmd("make build")] * 5, write())
    (stall,) = score_run(plan, run).stalls
    assert (stall.command, stall.from_step, stall.to_step, stall.repeats) == ("make build", 2, 6, 5)


def test_repeated_command_that_reaches_a_milestone_is_not_a_stall():
    data = make_plan()
    data["milestones"][0]["check"]["match"] = {"kind": "command", "command": "make"}
    plan = parse_plan(data)
    assert score_run(plan, events(*[cmd("make")] * 5)).stalls == []


def test_step_budget_overrun(plan):
    run = events(read(), write(), tr(True), write("docs/u.md", "export"), *[cmd("x%d" % i) for i in range(20)])
    s = score_run(plan, run)
    assert s.budget["steps_over"] and s.budget["steps_used"] == 24
    assert s.progress == 1.0 and s.verdict == "partial"


def test_token_and_minute_budgets():
    run = events(("command", {"command": "a", "tokens": 700, "minutes": 20}),
                 ("command", {"command": "b", "tokens": 700, "minutes": 20}))
    s = score_run(parse_plan(make_plan()), run)
    assert s.budget["tokens_used"] == 1400 and s.budget["tokens_over"]
    assert s.budget["minutes_over"]


def test_failed_verdict_below_threshold(plan):
    s = score_run(plan, events(read()))  # 1 of 7 weight
    assert s.verdict == "failed"
    assert score_run(plan, events(read()), failed_below=0.1).verdict == "partial"


def test_aggregate_report(plan):
    from long_horizon_eval import build_report
    good = score_run(plan, events(read(), write(), tr(True), write("docs/u.md", "export")))
    bad = score_run(plan, events(read(), write(), cmd("a")))
    reg = score_run(plan, events(read(), write(), tr(True), tr(False)))
    rep = build_report(plan, [("good", good), ("bad", bad), ("reg", reg)])
    assert rep.completion_rate == pytest.approx(1 / 3)
    assert rep.mean_progress == pytest.approx((1 + 3 / 7 + 3 / 7) / 3)
    assert rep.first_failure_counts == {"tests": 1, "docs": 1}
    assert rep.most_common_first_failure == "tests"
    assert rep.regression_rate == pytest.approx(1 / 3)
    assert rep.milestone_reach_rate["read"] == 1.0
