import json

from long_horizon_eval import parse_run_lines


def make_plan(**overrides):
    data = {
        "task_id": "t",
        "milestones": [
            {"id": "read", "weight": 1, "depends_on": [],
             "check": {"type": "event", "match": {"kind": "file_read", "path_prefix": "src/"}}},
            {"id": "code", "weight": 2, "depends_on": ["read"],
             "check": {"type": "event", "match": {"kind": "file_written", "path_prefix": "src/"}}},
            {"id": "tests", "weight": 3, "depends_on": ["code"],
             "check": {"type": "event", "match": {"kind": "test_run", "suite": "unit", "passed": True}}},
            {"id": "docs", "weight": 1, "depends_on": ["code"],
             "check": {"type": "event",
                       "match": {"kind": "file_written", "path_prefix": "docs/", "summary_contains": "export"}}},
        ],
        "budget": {"max_steps": 20, "max_tokens": 1000, "max_minutes": 30},
    }
    data.update(overrides)
    return data


def events(*items):
    """Build events from (kind, fields) pairs. Steps count from 1."""
    lines = []
    for i, (kind, fields) in enumerate(items, start=1):
        obj = {"step": i, "kind": kind}
        obj.update(fields)
        lines.append(json.dumps(obj))
    return parse_run_lines(lines)


def read(path="src/a.py"):
    return ("file_read", {"path": path})


def write(path="src/a.py", summary=""):
    return ("file_written", {"path": path, "summary": summary})


def tr(passed, suite="unit"):
    return ("test_run", {"suite": suite, "passed": passed})


def cmd(text):
    return ("command", {"command": text})
