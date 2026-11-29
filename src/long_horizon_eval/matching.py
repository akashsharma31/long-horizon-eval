"""How a milestone check is matched against a logged event.

A match is a dict of field conditions. Every condition must hold.

    "kind": "test_run"          the field equals the value
    "path_prefix": "src/api/"   the field "path" is a string starting with the value
    "summary_contains": "csv"   the field "summary" is a string containing the value
"""

from __future__ import annotations

from typing import Any, Dict

from .model import Event

PREFIX = "_prefix"
CONTAINS = "_contains"


def _equal(a: Any, b: Any) -> bool:
    # True == 1 in Python, a log that says passed: 1 must not satisfy passed: true.
    if isinstance(a, bool) or isinstance(b, bool):
        return isinstance(a, bool) and isinstance(b, bool) and a == b
    return a == b


def condition_holds(key: str, wanted: Any, fields: Dict[str, Any]) -> bool:
    if key.endswith(PREFIX) and len(key) > len(PREFIX):
        value = fields.get(key[: -len(PREFIX)])
        return isinstance(value, str) and value.startswith(wanted)
    if key.endswith(CONTAINS) and len(key) > len(CONTAINS):
        value = fields.get(key[: -len(CONTAINS)])
        return isinstance(value, str) and wanted in value
    return key in fields and _equal(fields[key], wanted)


def matches(match: Dict[str, Any], event: Event) -> bool:
    return all(condition_holds(k, v, event.fields) for k, v in match.items())


def contradicts(match: Dict[str, Any], event: Event) -> bool:
    """True when the event is the same kind of record as the match but says the opposite.

    The opposite is a boolean field of the match (passed: true) logged as its negation
    (passed: false), while every other condition still holds.
    """
    flipped = False
    for key, wanted in match.items():
        if isinstance(wanted, bool) and not key.endswith((PREFIX, CONTAINS)):
            actual = event.fields.get(key)
            if isinstance(actual, bool) and actual != wanted:
                flipped = True
                continue
        if not condition_holds(key, wanted, event.fields):
            return False
    return flipped


def area_of(match: Dict[str, Any]) -> Dict[str, Any]:
    """The part of a check that says where the work happens: kind and prefix fields."""
    return {k: v for k, v in match.items() if k == "kind" or k.endswith(PREFIX)}
