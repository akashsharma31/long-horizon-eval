"""Aggregate scores over many runs and render text."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

from .model import Plan
from .scoring import RunScore


@dataclass
class Report:
    task_id: str
    runs: List[Tuple[str, RunScore]]
    mean_progress: float
    completion_rate: float
    verdicts: Dict[str, int]
    first_failure_counts: Dict[str, int]
    most_common_first_failure: Optional[str]
    regression_rate: float
    stall_rate: float
    overrun_rate: float
    milestone_reach_rate: Dict[str, float]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "task_id": self.task_id,
            "runs": [dict(run=name, **score.to_dict()) for name, score in self.runs],
            "aggregate": {
                "runs": len(self.runs),
                "mean_progress": round(self.mean_progress, 4),
                "completion_rate": round(self.completion_rate, 4),
                "verdicts": self.verdicts,
                "first_failure_counts": self.first_failure_counts,
                "most_common_first_failure": self.most_common_first_failure,
                "regression_rate": round(self.regression_rate, 4),
                "stall_rate": round(self.stall_rate, 4),
                "overrun_rate": round(self.overrun_rate, 4),
                "milestone_reach_rate": {k: round(v, 4) for k, v in self.milestone_reach_rate.items()},
            },
        }


def build_report(plan: Plan, runs: List[Tuple[str, RunScore]]) -> Report:
    if not runs:
        raise ValueError("no runs to aggregate")
    n = len(runs)
    scores = [s for _, s in runs]
    verdicts = {v: sum(1 for s in scores if s.verdict == v) for v in ("complete", "partial", "failed")}
    ids = [m.id for m in plan.milestones]
    counts = {mid: sum(1 for s in scores if s.first_failure and s.first_failure.milestone == mid)
              for mid in ids}
    counts = {k: v for k, v in counts.items() if v}
    common = max(counts, key=lambda k: (counts[k], -ids.index(k))) if counts else None
    return Report(
        task_id=plan.task_id, runs=runs,
        mean_progress=sum(s.progress for s in scores) / n,
        completion_rate=verdicts["complete"] / n,
        verdicts=verdicts, first_failure_counts=counts, most_common_first_failure=common,
        regression_rate=sum(1 for s in scores if s.regressions) / n,
        stall_rate=sum(1 for s in scores if s.stalls) / n,
        overrun_rate=sum(1 for s in scores if s.budget["overrun"]) / n,
        milestone_reach_rate={mid: sum(1 for s in scores if mid in s.standing) / n for mid in ids},
    )


def _steps(a: int, b: int) -> str:
    return f"step {a}" if a == b else f"steps {a}-{b}"


def render_run(name: str, s: RunScore) -> str:
    b = s.budget
    lines = [
        f"run           {name}",
        f"verdict       {s.verdict}: {s.verdict_reason}",
        f"progress      {s.progress:.2f}  ({s.weight_standing:g} of {s.weight_total:g} weight)",
        "reached       " + (", ".join(f"{r['id']}@{r['step']}" for r in s.reached) or "none"),
        "not standing  " + (", ".join(s.unmet) or "none"),
    ]
    ff = s.first_failure
    if ff:
        how = "regressed" if ff.regressed else "never reached"
        lines.append(f"first failure {ff.milestone} ({how}), working {_steps(ff.from_step, ff.to_step)}")
    for r in s.regressions:
        tail = f", recovered at step {r.recovered_step}" if r.recovered_step else ""
        lines.append(f"regression    {r.milestone} reached at step {r.reached_step}, "
                     f"contradicted at step {r.regressed_step}{tail}")
    for a in s.abandoned:
        lines.append(f"abandoned     {a.milestone}: {a.events} event(s) in its area, "
                     f"{_steps(a.first_step, a.last_step)}, never reached")
    for st in s.stalls:
        lines.append(f"stall         '{st.command}' x{st.repeats}, {_steps(st.from_step, st.to_step)}")
    parts = [f"steps {b['steps_used']}/{b['max_steps']}"]
    if b["max_tokens"] is not None:
        parts.append(f"tokens {b['tokens_used']:g}/{b['max_tokens']:g}")
    if b["max_minutes"] is not None:
        parts.append(f"minutes {b['minutes_used']:g}/{b['max_minutes']:g}")
    lines.append("budget        " + ", ".join(parts) + ("  OVER" if b["overrun"] else ""))
    return "\n".join(lines)


def render_report(r: Report) -> str:
    width = max(len(name) for name, _ in r.runs)
    lines = [f"task {r.task_id}", ""]
    lines.append(f"{'run'.ljust(width)}  verdict   progress  first failure   regress  stalls  steps")
    for name, s in r.runs:
        ff = s.first_failure.milestone if s.first_failure else "-"
        lines.append(f"{name.ljust(width)}  {s.verdict.ljust(8)}  {s.progress:<8.2f}  {ff.ljust(14)}  "
                     f"{str(len(s.regressions)).ljust(7)}  {str(len(s.stalls)).ljust(6)}  "
                     f"{s.budget['steps_used']}/{s.budget['max_steps']}")
    n = len(r.runs)
    lines += [
        "",
        f"runs                      {n}",
        f"mean progress             {r.mean_progress:.2f}",
        f"completion rate           {r.completion_rate:.0%}  "
        f"({r.verdicts['complete']} complete, {r.verdicts['partial']} partial, {r.verdicts['failed']} failed)",
        f"regression rate           {r.regression_rate:.0%}",
        f"stall rate                {r.stall_rate:.0%}",
        f"budget overrun rate       {r.overrun_rate:.0%}",
    ]
    if r.most_common_first_failure:
        top = r.most_common_first_failure
        lines.append(f"most common first failure {top} ({r.first_failure_counts[top]} of {n} runs)")
    else:
        lines.append("most common first failure none")
    lines.append("milestones standing at the end of the run:")
    for mid, rate in r.milestone_reach_rate.items():
        lines.append(f"  {mid.ljust(12)} {rate:.0%}")
    return "\n".join(lines)
