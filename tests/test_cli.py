import json
from pathlib import Path

from long_horizon_eval.cli import main

from helpers import make_plan

EXAMPLES = Path(__file__).resolve().parent.parent / "examples"


def write_run(path, items):
    path.write_text("".join(json.dumps(dict(step=i, **e)) + "\n" for i, e in enumerate(items, 1)))


def setup(tmp_path, complete=True):
    plan = tmp_path / "plan.json"
    plan.write_text(json.dumps(make_plan()))
    items = [{"kind": "file_read", "path": "src/a"}, {"kind": "file_written", "path": "src/a"},
             {"kind": "test_run", "suite": "unit", "passed": True}]
    if complete:
        items.append({"kind": "file_written", "path": "docs/u.md", "summary": "export"})
    runs = tmp_path / "runs"
    runs.mkdir()
    write_run(runs / "one.jsonl", items)
    return plan, runs


def test_score_exit_0_for_complete_run(tmp_path, capsys):
    plan, runs = setup(tmp_path)
    assert main(["score", str(plan), str(runs / "one.jsonl")]) == 0
    assert "verdict       complete" in capsys.readouterr().out


def test_score_exit_1_for_partial_run(tmp_path):
    plan, runs = setup(tmp_path, complete=False)
    assert main(["score", str(plan), str(runs / "one.jsonl")]) == 1


def test_report_exit_1_when_any_run_incomplete(tmp_path):
    plan, runs = setup(tmp_path)
    write_run(runs / "two.jsonl", [{"kind": "command", "command": "ls"}])
    assert main(["report", str(plan), str(runs)]) == 1


def test_report_json_has_aggregate(tmp_path, capsys):
    plan, runs = setup(tmp_path)
    main(["report", str(plan), str(runs), "--json"])
    data = json.loads(capsys.readouterr().out)
    assert data["aggregate"]["runs"] == 1 and data["aggregate"]["completion_rate"] == 1.0


def test_bad_jsonl_exit_2_names_line(tmp_path, capsys):
    plan, runs = setup(tmp_path)
    (runs / "one.jsonl").write_text('{"step": 1, "kind": "x"}\nbroken\n')
    assert main(["report", str(plan), str(runs)]) == 2
    assert "line 2: invalid JSON" in capsys.readouterr().err


def test_bad_plan_exit_2(tmp_path, capsys):
    plan, runs = setup(tmp_path)
    plan.write_text("{}")
    assert main(["score", str(plan), str(runs / "one.jsonl")]) == 2
    assert "task_id" in capsys.readouterr().err


def test_shipped_examples_give_the_documented_verdicts(capsys):
    code = main(["report", str(EXAMPLES / "plan.json"), str(EXAMPLES / "runs"), "--json"])
    data = json.loads(capsys.readouterr().out)
    by_run = {r["run"]: r for r in data["runs"]}
    assert code == 1
    assert by_run["clean"]["verdict"] == "complete"
    assert by_run["late-regression"]["regressions"][0]["milestone"] == "unit_tests"
    assert by_run["stalled-loop"]["stalls"]
    assert by_run["abandoned-docs"]["abandoned"][0]["milestone"] == "docs"
    assert by_run["over-budget"]["budget"]["steps_over"]
