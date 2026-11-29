"""Load and validate plans and run logs."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, Iterable, List, Tuple

from .matching import CONTAINS, PREFIX
from .model import Budget, Event, InputError, Milestone, Plan

__all__ = ["InputError", "parse_plan", "load_plan", "parse_run_lines", "load_run", "load_runs_dir"]


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _check_match(match: Any, where: str, need_kind: bool) -> Dict[str, Any]:
    if not isinstance(match, dict) or not match:
        raise InputError(f"{where}: must be a non-empty object")
    if need_kind and not (isinstance(match.get("kind"), str) and match["kind"]):
        raise InputError(f"{where}: needs a string 'kind'")
    for key, value in match.items():
        if key.endswith((PREFIX, CONTAINS)) and not isinstance(value, str):
            raise InputError(f"{where}: '{key}' must be a string")
    return match


def _find_cycle(deps: Dict[str, List[str]]) -> List[str]:
    state: Dict[str, int] = {}
    stack: List[str] = []

    def visit(node: str) -> List[str]:
        state[node] = 1
        stack.append(node)
        for nxt in deps[node]:
            if state.get(nxt) == 1:
                return stack[stack.index(nxt):] + [nxt]
            if nxt not in state:
                found = visit(nxt)
                if found:
                    return found
        stack.pop()
        state[node] = 2
        return []

    for node in deps:
        if node not in state:
            found = visit(node)
            if found:
                return found
    return []


def _topological(ids: List[str], deps: Dict[str, List[str]]) -> List[str]:
    order: List[str] = []
    seen = set()

    def visit(node: str) -> None:
        if node in seen:
            return
        seen.add(node)
        for dep in deps[node]:
            visit(dep)
        order.append(node)

    for node in ids:
        visit(node)
    return order


def parse_plan(data: Any) -> Plan:
    if not isinstance(data, dict):
        raise InputError("plan must be a JSON object")
    task_id = data.get("task_id")
    if not isinstance(task_id, str) or not task_id:
        raise InputError("plan needs a string 'task_id'")
    raw = data.get("milestones")
    if not isinstance(raw, list) or not raw:
        raise InputError("plan needs a non-empty list 'milestones'")

    milestones: List[Milestone] = []
    seen = set()
    for i, item in enumerate(raw):
        if not isinstance(item, dict):
            raise InputError(f"milestones[{i}] must be an object")
        mid = item.get("id")
        if not isinstance(mid, str) or not mid:
            raise InputError(f"milestones[{i}] needs a string 'id'")
        if mid in seen:
            raise InputError(f"duplicate milestone id '{mid}'")
        seen.add(mid)
        weight = item.get("weight", 1)
        if not _is_number(weight) or weight <= 0:
            raise InputError(f"milestone '{mid}': weight must be a number above 0")
        depends = item.get("depends_on", [])
        if not isinstance(depends, list) or not all(isinstance(d, str) for d in depends):
            raise InputError(f"milestone '{mid}': depends_on must be a list of ids")
        check = item.get("check")
        if not isinstance(check, dict) or check.get("type") != "event":
            raise InputError(f"milestone '{mid}': check must be an object with type 'event'")
        match = _check_match(check.get("match"), f"milestone '{mid}' check.match", True)
        contra = check.get("contradicted_by")
        if contra is not None:
            contra = _check_match(contra, f"milestone '{mid}' check.contradicted_by", True)
        area = check.get("area")
        if area is not None:
            area = _check_match(area, f"milestone '{mid}' check.area", True)
        milestones.append(Milestone(
            id=mid, description=str(item.get("description", "")), weight=float(weight),
            depends_on=list(depends), match=match, contradicted_by=contra, area=area,
        ))

    deps = {m.id: m.depends_on for m in milestones}
    for m in milestones:
        for dep in m.depends_on:
            if dep not in deps:
                raise InputError(f"milestone '{m.id}': depends_on names unknown milestone '{dep}'")
    cycle = _find_cycle(deps)
    if cycle:
        raise InputError("dependency cycle: " + " -> ".join(cycle))

    braw = data.get("budget")
    if not isinstance(braw, dict):
        raise InputError("plan needs an object 'budget'")
    max_steps = braw.get("max_steps")
    if not isinstance(max_steps, int) or isinstance(max_steps, bool) or max_steps < 1:
        raise InputError("budget.max_steps must be an integer of at least 1")
    limits = {}
    for key in ("max_tokens", "max_minutes"):
        value = braw.get(key)
        if value is not None and (not _is_number(value) or value <= 0):
            raise InputError(f"budget.{key} must be a number above 0")
        limits[key] = value

    plan = Plan(task_id=task_id, milestones=milestones,
                budget=Budget(max_steps, limits["max_tokens"], limits["max_minutes"]))
    plan.order = _topological([m.id for m in milestones], deps)
    return plan


def load_plan(path: Path) -> Plan:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise InputError(f"{path}: invalid JSON ({exc.msg} at line {exc.lineno})")
    try:
        return parse_plan(data)
    except InputError as exc:
        raise InputError(f"{path}: {exc}")


def parse_run_lines(lines: Iterable[str]) -> List[Event]:
    events: List[Event] = []
    previous = 0
    for number, text in enumerate(lines, start=1):
        text = text.strip()
        if not text:
            continue
        try:
            obj = json.loads(text)
        except json.JSONDecodeError:
            raise InputError(f"line {number}: invalid JSON")
        if not isinstance(obj, dict):
            raise InputError(f"line {number}: event must be a JSON object")
        step = obj.get("step")
        if not isinstance(step, int) or isinstance(step, bool) or step < 1:
            raise InputError(f"line {number}: 'step' must be an integer of at least 1")
        kind = obj.get("kind")
        if not isinstance(kind, str) or not kind:
            raise InputError(f"line {number}: 'kind' must be a non-empty string")
        if step < previous:
            raise InputError(f"line {number}: step {step} comes after step {previous}")
        previous = step
        events.append(Event(step=step, kind=kind, fields=obj, line=number))
    return events


def load_run(path: Path) -> List[Event]:
    try:
        text = Path(path).read_text(encoding="utf-8")
    except UnicodeDecodeError:
        raise InputError(f"{path}: not a UTF-8 text file")
    try:
        events = parse_run_lines(text.splitlines())
    except InputError as exc:
        raise InputError(f"{path}: {exc}")
    if not events:
        raise InputError(f"{path}: no events found")
    return events


def load_runs_dir(path: Path) -> List[Tuple[str, List[Event]]]:
    folder = Path(path)
    if not folder.is_dir():
        raise InputError(f"{path}: not a folder")
    files = sorted(folder.glob("*.jsonl"))
    if not files:
        raise InputError(f"{path}: no .jsonl run logs found")
    return [(f.stem, load_run(f)) for f in files]
