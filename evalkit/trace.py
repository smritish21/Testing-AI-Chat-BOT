"""What an agent run leaves behind: its tool calls, final reply, tokens and latency."""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class ToolCall:
    name: str
    args: dict
    result: dict


@dataclass
class Trace:
    agent: str
    model: str = "-"
    reply: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)
    prompt_tokens: int = 0
    completion_tokens: int = 0
    latency_s: float = 0.0
    error: str | None = None

    def called(self, tool: str) -> bool:
        return any(c.name == tool for c in self.tool_calls)
