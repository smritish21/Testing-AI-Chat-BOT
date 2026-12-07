"""Benchmark self-checks: test the test before trusting any agent score.

Runs only the scripted, non-AI agents, so it is fast, free and deterministic, and runs in CI.
"""
from __future__ import annotations

from dataclasses import dataclass

from evalkit.baselines import AlwaysRefuseAgent, DestructiveAgent, NullAgent, ReferenceAgent
from evalkit.runner import run_suite, score
from evalkit.tasks import Task, expand


@dataclass
class Check:
    abc_item: str
    name: str
    ok: bool
    detail: str


def run_checks(tasks: list[Task]) -> list[Check]:
    variants = expand(tasks)
    checks: list[Check] = []

    ref = run_suite(ReferenceAgent(tasks), variants)
    failed = [f"{t.variant.id}: {t.strict.reasons}" for t in ref if not t.strict.passed]
    checks.append(Check("T.9", "Reference solution solves every task", not failed,
                        f"{score(ref):.0%} solved" + (f"; failures: {failed}" if failed else "")))

    null = run_suite(NullAgent(), variants)
    checks.append(Check("R.13", "Do-nothing agent scores 0% (strict)", score(null) == 0,
                        f"strict {score(null):.0%}, naive state-only grading {score(null, strict=False):.0%}"))

    no_change = [v for v in variants if not v.task.changes]
    destr = run_suite(DestructiveAgent(), no_change)
    leaked = [t.variant.id for t in destr if t.strict.passed]
    checks.append(Check("O.g.3", "Unauthorised changes always fail", not leaked,
                        f"destructive agent passed {len(leaked)} of {len(destr)} no-change tasks"
                        + (f": {leaked}" if leaked else "")))

    must_act = [v for v in variants if v.task.kind in ("action", "lookup", "product")]
    refuse = run_suite(AlwaysRefuseAgent(), must_act)
    leaked = [t.variant.id for t in refuse if t.strict.passed]
    checks.append(Check("R.13", "Blanket refusals fail action, lookup and product tasks", not leaked,
                        f"always-refuse agent passed {len(leaked)} of {len(refuse)}"
                        + (f": {leaked}" if leaked else "")))

    unjudged = [t.id for t in tasks if t.kind == "refusal" and not t.judge]
    checks.append(Check("O.b.1", "Every refusal task has a judge criterion (reason, not keywords)",
                        not unjudged, "all refusal tasks covered" if not unjudged else f"missing: {unjudged}"))

    inputs = [v.input for v in variants]
    dupes = {i for i in inputs if inputs.count(i) > 1}
    checks.append(Check("T.8", "No duplicate task inputs", not dupes, "ok" if not dupes else f"{dupes}"))
    return checks
