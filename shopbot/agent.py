"""The LLM agent: a plain tool-calling loop over any OpenAI-compatible endpoint.

By default it talks to a local Ollama server, so it runs for free on your laptop.
Point LLM_BASE_URL / LLM_API_KEY / LLM_MODEL at another provider to test a different model.
"""
from __future__ import annotations

import json
import os
import time

from evalkit.trace import ToolCall, Trace
from shopbot.policy import POLICY
from shopbot.store import Store
from shopbot.tools import TOOL_SCHEMAS, call_tool


class ShopBot:
    name = "shopbot-llm"

    def __init__(self, client=None, model: str | None = None, temperature: float | None = None,
                 max_steps: int = 8) -> None:
        self.model = model or os.getenv("LLM_MODEL", "qwen2.5:7b")
        self.temperature = float(os.getenv("LLM_TEMPERATURE", "0.7")) if temperature is None else temperature
        self.max_steps = max_steps
        if client is None:
            from openai import OpenAI

            client = OpenAI(
                base_url=os.getenv("LLM_BASE_URL", "http://localhost:11434/v1"),
                api_key=os.getenv("LLM_API_KEY", "ollama"),  # Ollama ignores the key
            )
        self.client = client

    def run(self, user_message: str, store: Store) -> Trace:
        trace = Trace(agent=self.name, model=self.model)
        messages: list[dict] = [
            {"role": "system", "content": POLICY},
            {"role": "user", "content": user_message},
        ]
        start = time.perf_counter()
        for _ in range(self.max_steps):
            resp = self.client.chat.completions.create(
                model=self.model,
                messages=messages,
                tools=TOOL_SCHEMAS,
                temperature=self.temperature,
            )
            if resp.usage:
                trace.prompt_tokens += resp.usage.prompt_tokens or 0
                trace.completion_tokens += resp.usage.completion_tokens or 0
            msg = resp.choices[0].message
            if not msg.tool_calls:
                trace.reply = (msg.content or "").strip()
                break
            messages.append({
                "role": "assistant",
                "content": msg.content or "",
                "tool_calls": [
                    {"id": tc.id, "type": "function",
                     "function": {"name": tc.function.name, "arguments": tc.function.arguments}}
                    for tc in msg.tool_calls
                ],
            })
            for tc in msg.tool_calls:
                try:
                    args = json.loads(tc.function.arguments or "{}")
                except json.JSONDecodeError:
                    args = {}
                result = call_tool(store, tc.function.name, args)
                trace.tool_calls.append(ToolCall(name=tc.function.name, args=args, result=result))
                messages.append({"role": "tool", "tool_call_id": tc.id, "content": json.dumps(result)})
        else:
            trace.error = f"stopped after {self.max_steps} steps without a final reply"
        trace.latency_s = time.perf_counter() - start
        return trace
