"""Data classes for plans and run logs."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


class InputError(Exception):
    """Bad plan or run log. The message says where."""


@dataclass
class Milestone:
    id: str
    description: str
    weight: float
    depends_on: List[str]
    match: Dict[str, Any]
    contradicted_by: Optional[Dict[str, Any]] = None
    area: Optional[Dict[str, Any]] = None


@dataclass
class Budget:
    max_steps: int
    max_tokens: Optional[float] = None
    max_minutes: Optional[float] = None


@dataclass
class Plan:
    task_id: str
    milestones: List[Milestone]
    budget: Budget
    order: List[str] = field(default_factory=list)  # dependencies before dependants

    def milestone(self, milestone_id: str) -> Milestone:
        for m in self.milestones:
            if m.id == milestone_id:
                return m
        raise KeyError(milestone_id)

    @property
    def total_weight(self) -> float:
        return sum(m.weight for m in self.milestones)


@dataclass
class Event:
    step: int
    kind: str
    fields: Dict[str, Any]  # the whole logged object, including step and kind
    line: int = 0
