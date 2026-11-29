"""Score long agent runs against a milestone plan."""

from .io import InputError, load_plan, load_run, load_runs_dir, parse_plan, parse_run_lines
from .matching import matches
from .model import Budget, Event, Milestone, Plan
from .report import Report, build_report, render_report, render_run
from .scoring import RunScore, score_run

__all__ = [
    "InputError", "load_plan", "load_run", "load_runs_dir", "parse_plan", "parse_run_lines",
    "matches", "Budget", "Event", "Milestone", "Plan", "Report", "build_report",
    "render_report", "render_run", "RunScore", "score_run",
]
__version__ = "0.1.0"
