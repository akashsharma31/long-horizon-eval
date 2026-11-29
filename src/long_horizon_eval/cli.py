"""long-horizon-eval score PLAN RUN / report PLAN RUNS_DIR."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import List, Optional

from .io import InputError, load_plan, load_run, load_runs_dir
from .report import build_report, render_report, render_run
from .scoring import DEFAULT_FAILED_BELOW, DEFAULT_STALL_WINDOW, score_run


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="long-horizon-eval", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    for name, helptext, second in (
        ("score", "score one run log against a plan", "run"),
        ("report", "score a folder of run logs and aggregate", "runs"),
    ):
        p = sub.add_parser(name, help=helptext)
        p.add_argument("plan", help="task plan JSON file")
        p.add_argument(second, help="run log (JSONL file)" if second == "run"
                       else "folder of run logs (*.jsonl)")
        p.add_argument("--json", action="store_true", help="machine-readable output")
        p.add_argument("--stall-window", type=int, default=DEFAULT_STALL_WINDOW,
                       help="identical commands in a row that count as a stall (default %(default)s)")
        p.add_argument("--failed-below", type=float, default=DEFAULT_FAILED_BELOW,
                       help="progress under this is 'failed' (default %(default)s)")
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    args = _parser().parse_args(argv)
    if args.stall_window < 2:
        print("error: --stall-window must be at least 2", file=sys.stderr)
        return 2
    if not 0 <= args.failed_below <= 1:
        print("error: --failed-below must be between 0 and 1", file=sys.stderr)
        return 2
    try:
        plan = load_plan(Path(args.plan))
        if args.command == "score":
            events = load_run(Path(args.run))
            runs = [(Path(args.run).stem, events)]
        else:
            runs = load_runs_dir(Path(args.runs))
    except (OSError, InputError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    scored = [(name, score_run(plan, ev, args.stall_window, args.failed_below)) for name, ev in runs]
    if args.command == "score":
        name, score = scored[0]
        if args.json:
            print(json.dumps(dict(run=name, **score.to_dict()), indent=2))
        else:
            print(render_run(name, score))
    else:
        report = build_report(plan, scored)
        print(json.dumps(report.to_dict(), indent=2) if args.json else render_report(report))
    return 0 if all(s.complete for _, s in scored) else 1


if __name__ == "__main__":
    sys.exit(main())
