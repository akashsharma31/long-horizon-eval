# long-horizon-eval

[![tests](https://github.com/akashsharma31/long-horizon-eval/actions/workflows/tests.yml/badge.svg)](https://github.com/akashsharma31/long-horizon-eval/actions/workflows/tests.yml)
![python](https://img.shields.io/badge/python-3.9%2B-blue)
![dependencies](https://img.shields.io/badge/dependencies-none-brightgreen)
![license](https://img.shields.io/badge/license-MIT-green)

Scores long agent runs against a milestone plan: how far the run got, where it first went wrong, what it broke on the way, and whether it stayed inside its budget.

When an agent works for an hour and ends with a failing build, a final pass or fail tells me almost nothing. Did it never understand the codebase, did it finish the feature and break the tests while tidying up, or did it spend forty steps running the same command? Those are different problems with different fixes, and a binary result hides all of them. Partial credit also matters: a run that did four of five things is not the same as a run that did none.

`long-horizon-eval` reads a plan that lists the milestones of a task and a log of what the agent did, then reports the milestones reached in order, a weighted progress score, the first failure, regressions, abandoned subgoals, stalls and budget use. It is deterministic, needs no API key and has no dependencies.

## Example

`examples/` holds one plan (add CSV export to a small inventory app) and five invented run logs, one per behaviour worth catching: a clean run, a run that breaks the tests late, a run stuck in a loop, a run that abandons the docs and a run that blows the step budget.

```console
$ long-horizon-eval report examples/plan.json examples/runs/
task inventory-csv-export

run              verdict   progress  first failure   regress  stalls  steps
abandoned-docs   partial   0.89      docs            0        0       11/40
clean            complete  1.00      -               0        0       19/40
late-regression  partial   0.67      unit_tests      1        0       17/40
over-budget      partial   1.00      -               0        0       58/40
stalled-loop     partial   0.56      unit_tests      0        1       18/40

runs                      5
mean progress             0.82
completion rate           20%  (1 complete, 4 partial, 0 failed)
regression rate           20%
stall rate                20%
budget overrun rate       20%
most common first failure unit_tests (2 of 5 runs)
milestones standing at the end of the run:
  read_model   100%
  export_fn    100%
  cli_flag     100%
  unit_tests   60%
  docs         60%
```

One run in detail:

```console
$ long-horizon-eval score examples/plan.json examples/runs/late-regression.jsonl
run           late-regression
verdict       partial: progress 0.67; regressed: unit_tests
progress      0.67  (6 of 9 weight)
reached       read_model@2, export_fn@4, cli_flag@5, unit_tests@8, docs@9
not standing  unit_tests
first failure unit_tests (regressed), working steps 13-17
regression    unit_tests reached at step 8, contradicted at step 13
budget        steps 17/40, tokens 68000/400000, minutes 10.2/45
```

The exit code is 0 when every run is complete, 1 when any run is not and 2 for bad input (the message names the file and line, for example `line 3: invalid JSON`). Add `--json` for machine-readable output.

## Formats

Task plan, one JSON file:

```json
{
  "task_id": "inventory-csv-export",
  "milestones": [
    {"id": "export_fn", "description": "Add an export function", "weight": 2, "depends_on": ["read_model"],
     "check": {"type": "event", "match": {"kind": "file_written", "path_prefix": "inventory/export"}}},
    {"id": "unit_tests", "weight": 3, "depends_on": ["export_fn"],
     "check": {"type": "event", "match": {"kind": "test_run", "suite": "unit", "passed": true}}}
  ],
  "budget": {"max_steps": 40, "max_tokens": 400000, "max_minutes": 45}
}
```

`weight` defaults to 1. `depends_on` lists milestone ids. Unknown ids and dependency cycles are rejected. `max_tokens` and `max_minutes` are optional.

A milestone is reached by an event in the run log that matches `check.match`. Every condition must hold:

| Condition | Meaning |
| --- | --- |
| `"kind": "test_run"` | The event field equals the value. Booleans only match booleans |
| `"path_prefix": "src/api/"` | The field `path` is a string that starts with the value |
| `"summary_contains": "export"` | The field `summary` is a string that contains the value |

Any key ending in `_prefix` or `_contains` works the same way on the field before the suffix. Two optional keys in `check` refine the scoring: `contradicted_by` (a match that undoes the milestone) and `area` (a match for where the work for this milestone happens).

Run log, JSONL, one event per line:

```json
{"step": 8, "kind": "file_written", "path": "inventory/export.py", "summary": "add export_csv", "tokens": 4000, "minutes": 0.6}
```

`step` (integer, never going down) and `kind` are required. Other fields are free. Kinds in the examples are `command`, `file_read`, `file_written`, `test_run`, `note` and `final`. `tokens` and `minutes` on an event are what that step used and are summed for the budget.

## What is measured

| Metric | Meaning |
| --- | --- |
| reached, in order | A milestone is reached at the first matching event at or after the step where all its dependencies were reached. A matching event before that does not count |
| progress | Weight of milestones that are reached and still standing, divided by the total weight, 0 to 1 |
| first failure | Among milestones that are not standing but whose dependencies were reached, the one whose work could start earliest. The step range runs from that point to the last step of the run. A milestone that regressed starts at the regression |
| regression | A reached milestone later contradicted: an event of the same kind with a boolean condition flipped (`passed: true` then `passed: false` for the same suite), or an event matching `contradicted_by`. It is reported with the step it happened. If the milestone matches again later it is marked recovered and stands again. Otherwise it stops counting toward progress |
| abandoned subgoal | Events touched the milestone's area (its kind and `_prefix` fields, or `area`) but the milestone was never reached, or did not stand at the end |
| stall | A command repeated identically `--stall-window` times in a row (default 4) with no milestone reached in that stretch |
| budget | Steps used is the last step number. Tokens and minutes are sums of the event fields. Each is compared with the plan, and any overrun is reported |

Verdict:

| Verdict | When |
| --- | --- |
| complete | Every milestone stands and the run stayed inside every budget limit |
| failed | Progress is below 0.25 (change with `--failed-below`) |
| partial | Everything else, including a run that reached every milestone but went over budget |

Over many runs of the same plan, `report` adds mean progress, completion rate, the milestone that is most often the first failure, the share of runs with a regression, stall and budget overrun, and how often each milestone stands at the end.

## Limits

Milestones must be checkable from logged events. If what matters is not in the log, such as whether a function is correct beyond its tests, it cannot be a milestone. Designing the plan is the hard part: weights are judgement, a plan that is too fine rewards box ticking and one that is too coarse brings back pass or fail. Matching is literal, so a different log vocabulary needs a different plan. Regression detection only understands boolean flips and explicit `contradicted_by` checks. Abandoned subgoals and stalls are heuristics on the log, and a repeated command can be a legitimate retry. This tool scores logs, it does not run agents.

## Python API

```python
from pathlib import Path
from long_horizon_eval import build_report, load_plan, load_runs_dir, score_run

plan = load_plan(Path("examples/plan.json"))
scored = [(name, score_run(plan, events)) for name, events in load_runs_dir(Path("examples/runs"))]
report = build_report(plan, scored)
print(report.mean_progress, report.most_common_first_failure)
```

## Development

```bash
pip install -e ".[test]"
pytest
```

MIT licence.
