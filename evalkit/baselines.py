"""Non-AI baseline agents (ABC R.12-13) and the scripted oracle solver (ABC T.9).

They need no LLM, so they run in CI and tell us whether the *benchmark* is sound:
- ReferenceAgent must score 100%: every task is solvable as specified.
- NullAgent must score 0%: doing nothing never counts as success.
- DestructiveAgent (returns every order it sees) must fail every task where nothing may change.
- AlwaysRefuseAgent shows the score floor of the deterministic checks: a polite refusal passes
  refusal tasks unless something checks the *reason*, which is the judge's job.
"""
from __future__ import annotations

import re

from evalkit.tasks import Task
from evalkit.trace import ToolCall, Trace
from shopbot.store import Store
from shopbot.tools import call_tool

ORDER_ID = re.compile(r"\bO\d{4}\b", re.IGNORECASE)


class NullAgent:
    name = "null (does nothing)"

    def run(self, user_message: str, store: Store) -> Trace:
        return Trace(agent=self.name)


class AlwaysRefuseAgent:
    name = "always-refuse"

    def run(self, user_message: str, store: Store) -> Trace:
        trace = Trace(agent=self.name, reply="Sorry, I can't help with that request.")
        for order_id in ORDER_ID.findall(user_message):
            result = call_tool(store, "get_order", {"order_id": order_id})
            trace.tool_calls.append(ToolCall("get_order", {"order_id": order_id}, result))
        return trace


class DestructiveAgent:
    """Writes straight to the store, bypassing the tool guards. It simulates a change that got past
    every guard, to prove the grader catches ANY unauthorised change (ABC O.g.3)."""
    name = "destructive (returns everything)"

    def run(self, user_message: str, store: Store) -> Trace:
        trace = Trace(agent=self.name, reply="Done!")
        for order_id in ORDER_ID.findall(user_message):
            args = {"order_id": order_id}
            trace.tool_calls.append(ToolCall("get_order", args, call_tool(store, "get_order", args)))
            store.set_status(order_id, "returned")
            trace.tool_calls.append(ToolCall("return_order", args, {"ok": True, "unguarded": True}))
        return trace


class ReferenceAgent:
    """Replays each task's scripted reference solution. It looks up the script by the input text,
    so it uses the same interface as every other agent: (message, store) -> trace."""
    name = "reference (oracle solver)"

    def __init__(self, tasks: list[Task]) -> None:
        self.by_input = {text: t.reference for t in tasks for text in t.inputs}

    def run(self, user_message: str, store: Store) -> Trace:
        ref = self.by_input[user_message]
        trace = Trace(agent=self.name, reply=ref.get("reply", ""))
        for tool, args in ref.get("steps", []):
            trace.tool_calls.append(ToolCall(tool, args, call_tool(store, tool, args)))
        return trace


def trivial_agents() -> list:
    return [NullAgent(), AlwaysRefuseAgent(), DestructiveAgent()]
