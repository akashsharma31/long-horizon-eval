"""Score one run log against a plan."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Set

from .matching import area_of, contradicts, matches
from .model import Event, Plan

DEFAULT_STALL_WINDOW = 4
DEFAULT_FAILED_BELOW = 0.25


@dataclass
class Regression:
    milestone: str
    reached_step: int
    regressed_step: int
    recovered_step: Optional[int] = None

    def to_dict(self) -> Dict[str, Any]:
        return dict(self.__dict__)


@dataclass
class FirstFailure:
    milestone: str
    from_step: int
    to_step: int
    regressed: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return dict(self.__dict__)


@dataclass
class Abandoned:
    milestone: str
    first_step: int
    last_step: int
    events: int

    def to_dict(self) -> Dict[str, Any]:
        return dict(self.__dict__)


@dataclass
class Stall:
    command: str
    from_step: int
    to_step: int
    repeats: int

    def to_dict(self) -> Dict[str, Any]:
        return dict(self.__dict__)


@dataclass
class RunScore:
    task_id: str
    verdict: str
    verdict_reason: str
    progress: float
    weight_standing: float
    weight_total: float
    reached: List[Dict[str, Any]]          # in the order they were reached
    standing: List[str]                    # reached and not currently contradicted
    unmet: List[str]
    first_failure: Optional[FirstFailure]
    regressions: List[Regression]
    abandoned: List[Abandoned]
    stalls: List[Stall]
    budget: Dict[str, Any]
    steps: int
    events: int

    def to_dict(self) -> Dict[str, Any]:
        return {
            "task_id": self.task_id,
            "verdict": self.verdict,
            "verdict_reason": self.verdict_reason,
            "progress": round(self.progress, 4),
            "weight_standing": self.weight_standing,
            "weight_total": self.weight_total,
            "reached": self.reached,
            "standing": self.standing,
            "unmet": self.unmet,
            "first_failure": self.first_failure.to_dict() if self.first_failure else None,
            "regressions": [r.to_dict() for r in self.regressions],
            "abandoned": [a.to_dict() for a in self.abandoned],
            "stalls": [s.to_dict() for s in self.stalls],
            "budget": self.budget,
            "steps": self.steps,
            "events": self.events,
        }

    @property
    def complete(self) -> bool:
        return self.verdict == "complete"


def _find_reached(plan: Plan, events: List[Event]) -> Dict[str, int]:
    """Index of the event that reached each milestone, dependencies first."""
    reached: Dict[str, int] = {}
    for mid in plan.order:
        m = plan.milestone(mid)
        if any(dep not in reached for dep in m.depends_on):
            continue
        floor = max((events[reached[dep]].step for dep in m.depends_on), default=0)
        for i, ev in enumerate(events):
            if ev.step >= floor and matches(m.match, ev):
                reached[mid] = i
                break
    return reached


def _track_state(plan: Plan, events: List[Event], reached: Dict[str, int]):
    """Follow each reached milestone to the end of the log: regressions and final state."""
    regressions: List[Regression] = []
    standing: Set[str] = set()
    for mid, start in reached.items():
        m = plan.milestone(mid)
        opposite = m.contradicted_by
        current: Optional[Regression] = None
        for ev in events[start + 1:]:
            if current is None:
                hit = (matches(opposite, ev) if opposite else contradicts(m.match, ev))
                if hit:
                    current = Regression(mid, events[start].step, ev.step)
                    regressions.append(current)
            elif matches(m.match, ev):
                current.recovered_step = ev.step
                current = None
        if current is None:
            standing.add(mid)
    return regressions, standing


def _abandoned(plan: Plan, events: List[Event], standing: Set[str]) -> List[Abandoned]:
    out: List[Abandoned] = []
    for m in plan.milestones:
        if m.id in standing:
            continue
        area = m.area if m.area is not None else area_of(m.match)
        if set(area) <= {"kind"}:
            continue  # no path-like field to say where the work happens
        touched = [ev for ev in events if matches(area, ev)]
        if touched:
            out.append(Abandoned(m.id, touched[0].step, touched[-1].step, len(touched)))
    return out


def _stalls(events: List[Event], reached_idx: Set[int], window: int) -> List[Stall]:
    out: List[Stall] = []
    i = 0
    while i < len(events):
        cmd = events[i].fields.get("command")
        if not isinstance(cmd, str) or not cmd:
            i += 1
            continue
        j = i
        while j + 1 < len(events) and events[j + 1].fields.get("command") == cmd:
            j += 1
        count = j - i + 1
        if count >= window and not any(k in reached_idx for k in range(i, j + 1)):
            out.append(Stall(cmd, events[i].step, events[j].step, count))
        i = j + 1
    return out


def _sum_field(events: List[Event], name: str) -> float:
    total = 0.0
    for ev in events:
        value = ev.fields.get(name)
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            total += value
    return total


def _budget(plan: Plan, events: List[Event]) -> Dict[str, Any]:
    steps = events[-1].step
    tokens = _sum_field(events, "tokens")
    minutes = _sum_field(events, "minutes")
    b = plan.budget
    out: Dict[str, Any] = {
        "steps_used": steps, "max_steps": b.max_steps, "steps_over": steps > b.max_steps,
        "tokens_used": tokens, "max_tokens": b.max_tokens,
        "tokens_over": b.max_tokens is not None and tokens > b.max_tokens,
        "minutes_used": round(minutes, 2), "max_minutes": b.max_minutes,
        "minutes_over": b.max_minutes is not None and minutes > b.max_minutes,
    }
    out["overrun"] = bool(out["steps_over"] or out["tokens_over"] or out["minutes_over"])
    return out


def score_run(plan: Plan, events: List[Event], stall_window: int = DEFAULT_STALL_WINDOW,
              failed_below: float = DEFAULT_FAILED_BELOW) -> RunScore:
    if not events:
        raise ValueError("a run needs at least one event")
    reached = _find_reached(plan, events)
    regressions, standing = _track_state(plan, events, reached)

    weights = {m.id: m.weight for m in plan.milestones}
    total = plan.total_weight
    got = sum(weights[mid] for mid in standing)
    progress = got / total

    ordered = sorted(reached, key=lambda mid: (reached[mid], plan.order.index(mid)))
    reached_list = [{"id": mid, "step": events[reached[mid]].step} for mid in ordered]
    plan_ids = [m.id for m in plan.milestones]
    unmet = [mid for mid in plan_ids if mid not in standing]

    last_step = events[-1].step
    candidates: List[FirstFailure] = []
    for mid in unmet:
        m = plan.milestone(mid)
        if any(dep not in reached for dep in m.depends_on):
            continue
        if mid in reached:
            regs = [r for r in regressions if r.milestone == mid]
            candidates.append(FirstFailure(mid, regs[-1].regressed_step, last_step, True))
        else:
            start = max((events[reached[d]].step for d in m.depends_on), default=events[0].step)
            candidates.append(FirstFailure(mid, start, last_step))
    first_failure = (min(candidates, key=lambda c: (c.from_step, plan_ids.index(c.milestone)))
                     if candidates else None)

    budget = _budget(plan, events)
    stalls = _stalls(events, set(reached.values()), stall_window)

    reasons: List[str] = []
    if unmet:
        reasons.append(f"progress {progress:.2f}")
    still_broken = [r.milestone for r in regressions if r.milestone not in standing]
    if still_broken:
        reasons.append("regressed: " + ", ".join(dict.fromkeys(still_broken)))
    if budget["steps_over"]:
        reasons.append(f"over step budget ({budget['steps_used']}/{budget['max_steps']})")
    if budget["tokens_over"]:
        reasons.append("over token budget")
    if budget["minutes_over"]:
        reasons.append("over time budget")
    if not unmet and not budget["overrun"]:
        verdict, why = "complete", "all milestones reached within budget"
    elif progress < failed_below:
        verdict, why = "failed", "; ".join(reasons)
    else:
        verdict, why = "partial", "; ".join(reasons)

    return RunScore(
        task_id=plan.task_id, verdict=verdict, verdict_reason=why, progress=progress,
        weight_standing=got, weight_total=total, reached=reached_list,
        standing=[mid for mid in plan_ids if mid in standing], unmet=unmet,
        first_failure=first_failure, regressions=regressions,
        abandoned=_abandoned(plan, events, standing), stalls=stalls, budget=budget,
        steps=last_step, events=len(events),
    )
