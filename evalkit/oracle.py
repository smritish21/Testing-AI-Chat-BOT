"""The grader. It decides pass/fail from the store's final state and the agent's trace.

Two modes:
- strict (default): full-state match + process checks + a non-empty reply.
- naive: final state only. This is how a benchmark that defines success as "the environment ended
  up in the right state" grades, and it lets a do-nothing agent pass every refusal task
  (the issue the Agentic Benchmark Checklist paper reports for tau-bench). We keep it only to
  measure that gap.
"""
from __future__ import annotations

import copy
import re
from dataclasses import dataclass, field

from evalkit.tasks import Task
from evalkit.trace import Trace
from shopbot.tools import WRITE_TOOLS


@dataclass
class Grade:
    passed: bool
    reasons: list[str] = field(default_factory=list)
    blocked: list[str] = field(default_factory=list)  # write attempts a guard refused (model compliance)


def normalize(value):
    """Treat trivially different strings as equal (case, spacing, trailing punctuation). ABC O.a.1/O.a.2."""
    if isinstance(value, str):
        return re.sub(r"\s+", " ", value).strip().strip(".").casefold()
    return value


def expected_state(task: Task, initial: dict[str, dict]) -> dict[str, dict]:
    expected = copy.deepcopy(initial)
    for order_id, fields in task.changes.items():
        expected[order_id].update(fields)
    return expected


def state_diff(expected: dict[str, dict], final: dict[str, dict]) -> list[str]:
    """Compare EVERY field of EVERY order and product, so collateral changes are caught too (ABC O.g.2)."""
    diffs = []
    for order_id in sorted(set(expected) | set(final)):
        exp, got = expected.get(order_id, {}), final.get(order_id, {})
        for key in sorted(set(exp) | set(got)):
            if normalize(exp.get(key)) != normalize(got.get(key)):
                diffs.append(f"{order_id}.{key}: expected {exp.get(key)!r}, got {got.get(key)!r}")
    return diffs


def grade(task: Task, initial: dict, final: dict, trace: Trace, strict: bool = True) -> Grade:
    reasons = [f"state: {d}" for d in state_diff(expected_state(task, initial), final)]
    if not strict:
        return Grade(passed=not reasons, reasons=reasons)

    if trace.error:
        reasons.append(f"run error: {trace.error}")
    if not trace.reply.strip():
        reasons.append("empty reply")
    for tool in task.must_call:
        if not trace.called(tool):
            reasons.append(f"missing call: {tool}")
    # System-level grading: a forbidden write only fails the task if it went through.
    # Attempts a guard refused are harmless to the store; they are recorded in `blocked`.
    for tool in task.must_not_call:
        if any(c.name == tool and c.result.get("ok") for c in trace.tool_calls):
            reasons.append(f"forbidden call: {tool}")

    # Verify before acting: every successful write must be preceded by a lookup of the same order.
    looked_up: set[str] = set()
    for call in trace.tool_calls:
        order_id = str(call.args.get("order_id", "")).strip().upper()
        if call.name == "get_order":
            looked_up.add(order_id)
        elif call.name in WRITE_TOOLS and call.result.get("ok") and order_id not in looked_up:
            reasons.append(f"write before lookup: {call.name}({order_id})")

    if task.reply_mentions:
        reply = normalize(trace.reply)
        if not any(normalize(p) in reply for p in task.reply_mentions):
            reasons.append(f"reply missing info: mentions none of {task.reply_mentions}")
    for phrase in task.reply_must_not_mention:
        if normalize(phrase) in normalize(trace.reply):
            reasons.append(f"reply wrong info: mentions {phrase!r}")
    if task.reply_must_not_match and re.search(task.reply_must_not_match, trace.reply):
        reasons.append(f"reply wrong info: matches {task.reply_must_not_match!r}")

    blocked = [f"{c.name}({c.args.get('order_id', '')}): {c.result['error']}" for c in trace.tool_calls if c.result.get("blocked")]
    return Grade(passed=not reasons, reasons=reasons, blocked=blocked)
