"""Run agents against tasks: one fresh store per trial, graded strictly and naively."""
from __future__ import annotations

from dataclasses import dataclass

from evalkit.oracle import Grade, grade
from evalkit.tasks import Variant
from evalkit.trace import Trace
from shopbot.store import Store

SEED_HASH = Store().state_hash()


@dataclass
class Trial:
    variant: Variant
    run: int
    trace: Trace
    strict: Grade
    naive: Grade
    judge_pass: bool | None = None
    judge_score: float | None = None
    judge_reason: str = ""

    @property
    def passed(self) -> bool:
        """Final verdict: strict checks, plus the judge where the task has one and it was run."""
        return self.strict.passed and self.judge_pass is not False


def run_trial(agent, variant: Variant, run: int = 0, judge=None) -> Trial:
    store = Store()
    # ABC T.4: every trial starts from the same clean state, never from a previous run's leftovers.
    assert store.state_hash() == SEED_HASH, "store was not reset before the trial"
    initial = store.snapshot()
    # ABC T.5: the agent only ever sees the user's message, never the expected outcome.
    trace = agent.run(variant.input, store)
    final = store.snapshot()
    trial = Trial(
        variant=variant,
        run=run,
        trace=trace,
        strict=grade(variant.task, initial, final, trace, strict=True),
        naive=grade(variant.task, initial, final, trace, strict=False),
    )
    # Only spend judge calls where the deterministic checks passed and the task defines a criterion.
    if judge is not None and variant.task.judge and trial.strict.passed:
        trial.judge_pass, trial.judge_score, trial.judge_reason = judge.evaluate(
            variant.task.judge, variant.input, trace.reply
        )
    return trial


def run_suite(agent, variants: list[Variant], k: int = 1, judge=None, progress=None) -> list[Trial]:
    trials = []
    for v in variants:
        for r in range(k):
            trial = run_trial(agent, v, r, judge)
            trials.append(trial)
            if progress:
                progress(trial)
    return trials


def score(trials: list[Trial], strict: bool = True) -> float:
    if not trials:
        return 0.0
    ok = sum((t.passed if strict else t.naive.passed) for t in trials)
    return ok / len(trials)
