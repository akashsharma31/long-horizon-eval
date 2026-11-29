import json

import pytest

from long_horizon_eval import InputError, load_run, load_runs_dir, parse_plan, parse_run_lines

from helpers import make_plan


def test_valid_plan_orders_dependencies_first():
    plan = parse_plan(make_plan())
    assert plan.order.index("read") < plan.order.index("code") < plan.order.index("tests")
    assert plan.total_weight == 7


def test_weight_defaults_to_one():
    data = make_plan()
    del data["milestones"][0]["weight"]
    assert parse_plan(data).milestones[0].weight == 1


def test_unknown_dependency_id_is_rejected():
    data = make_plan()
    data["milestones"][1]["depends_on"] = ["nope"]
    with pytest.raises(InputError, match="unknown milestone 'nope'"):
        parse_plan(data)


def test_dependency_cycle_is_rejected():
    data = make_plan()
    data["milestones"][0]["depends_on"] = ["tests"]
    with pytest.raises(InputError, match="dependency cycle: .*read"):
        parse_plan(data)


def test_duplicate_ids_rejected():
    data = make_plan()
    data["milestones"][1]["id"] = "read"
    with pytest.raises(InputError, match="duplicate"):
        parse_plan(data)


@pytest.mark.parametrize("weight", [0, True])
def test_bad_weight_rejected(weight):
    data = make_plan()
    data["milestones"][0]["weight"] = weight
    with pytest.raises(InputError, match="weight"):
        parse_plan(data)


def test_check_needs_kind():
    data = make_plan()
    data["milestones"][0]["check"]["match"] = {"path_prefix": "src/"}
    with pytest.raises(InputError, match="kind"):
        parse_plan(data)


def test_budget_needs_max_steps():
    with pytest.raises(InputError, match="max_steps"):
        parse_plan(make_plan(budget={"max_tokens": 5}))


def test_malformed_jsonl_error_names_the_line():
    lines = ['{"step": 1, "kind": "command"}', "", "{not json}"]
    with pytest.raises(InputError, match="line 3: invalid JSON"):
        parse_run_lines(lines)


def test_event_without_step_names_the_line():
    with pytest.raises(InputError, match="line 2: 'step'"):
        parse_run_lines(['{"step": 1, "kind": "a"}', '{"kind": "a"}'])


def test_steps_going_backwards_are_rejected():
    with pytest.raises(InputError, match="line 2: step 1 comes after step 4"):
        parse_run_lines(['{"step": 4, "kind": "a"}', '{"step": 1, "kind": "a"}'])


def test_empty_run_file_rejected(tmp_path):
    f = tmp_path / "r.jsonl"
    f.write_text("\n")
    with pytest.raises(InputError, match="no events"):
        load_run(f)


def test_load_run_error_includes_file_name(tmp_path):
    f = tmp_path / "bad.jsonl"
    f.write_text("oops\n")
    with pytest.raises(InputError, match="bad.jsonl: line 1"):
        load_run(f)
