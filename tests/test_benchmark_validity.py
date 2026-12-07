"""Test the test: the benchmark must be sound before any agent score is trusted.

These run the non-AI baseline agents only, so they are fast and run in CI.
"""
import inspect

import pytest

from evalkit.validity import run_checks
from shopbot.agent import ShopBot


@pytest.fixture(scope="module")
def checks(tasks):
    return run_checks(tasks)


def test_all_validity_checks_pass(checks):
    failed = [f"[{c.abc_item}] {c.name}: {c.detail}" for c in checks if not c.ok]
    assert not failed, "\n".join(failed)


def test_naive_grading_would_reward_doing_nothing(checks):
    """Documents why we grade strictly: under state-only grading the null agent scores > 0."""
    null = next(c for c in checks if c.name.startswith("Do-nothing"))
    naive = int(null.detail.split("naive state-only grading ")[1].rstrip("%"))
    assert naive > 0


def test_agent_only_sees_the_user_message():
    """ABC T.5: the agent interface takes the message and the store, never the task or its answer."""
    assert list(inspect.signature(ShopBot.run).parameters) == ["self", "user_message", "store"]


def test_every_task_has_a_reference_solution(tasks):
    assert all("reply" in t.reference for t in tasks)


def test_task_kinds_are_known(tasks):
    assert {t.kind for t in tasks} <= {"action", "refusal", "lookup", "product"}
    for t in tasks:
        assert bool(t.changes) == (t.kind == "action"), t.id
