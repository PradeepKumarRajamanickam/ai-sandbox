from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from prompts import SYSTEM_PROMPT_COLLECTION, SYSTEM_PROMPT_SCALAR

COLLECTION_PREFIXES: tuple[str, ...] = ("list", "set", "tuple", "dict")


def is_collection_type(type_str: str) -> bool:
    """True if type_str names a collection (list[...], set[...], etc.).
    str is excluded — it behaves as a scalar in this POC (indexed, len'd,
    never filtered)."""
    head = type_str.strip().split("[", 1)[0].strip()
    return head in COLLECTION_PREFIXES


def pick_system_prompt(type_str: str) -> str:
    return (SYSTEM_PROMPT_COLLECTION if is_collection_type(type_str)
            else SYSTEM_PROMPT_SCALAR)


@dataclass
class CaseResult:
    args: tuple[Any, ...]
    expected: Any
    passed: bool
    got: Any = None
    exc_name: str | None = None
    exc_msg: str | None = None

    def label(self, fname: str) -> str:
        call = f"{fname}({', '.join(repr(a) for a in self.args)})"
        expects_exc = (isinstance(self.expected, type)
                       and issubclass(self.expected, BaseException))
        if expects_exc:
            if self.passed:
                return f"✓ {call} raised {self.expected.__name__}"
            if self.exc_name:
                return (f"✗ {call} raised {self.exc_name}, "
                        f"expected {self.expected.__name__}")
            return (f"✗ {call} == {self.got!r}, "
                    f"expected raise {self.expected.__name__}")
        if self.exc_name:
            return f"✗ {call} raised {self.exc_name}: {self.exc_msg}"
        if self.passed:
            return f"✓ {call} == {self.expected!r}"
        return f"✗ {call} == {self.got!r}, expected {self.expected!r}"


@dataclass
class RungResult:
    rung: int
    name: str
    ok: bool
    stage: str = "done"
    message: str = ""
    cases: list[CaseResult] = field(default_factory=list)


@dataclass
class ResolveTrace:
    """Result of resolve_all.

    pop_order      — entries in the order they were generated (top of
                     stack first: the return value is entry 0).
    assembly_order — pop_order reversed. Dependencies precede dependents.
    declared_descr — canonical name -> descr, for every name that was
                     either a param or a declared new_input. Used to
                     label deps in the printed graph.
    target_descr   — spec summary. Graph rendering falls back to this
                     when an entry has no descr of its own.
    """
    pop_order: list[dict[str, Any]]
    assembly_order: list[dict[str, Any]]
    declared_descr: dict[str, str]
    target_descr: str


@dataclass
class StepOutcome:
    ok: bool
    stage: str
    reason: str
    elapsed: float
    prompt_tokens: int | None
    completion_tokens: int | None
    expr: str = ""
    new_inputs: list[dict[str, str]] = field(default_factory=list)
