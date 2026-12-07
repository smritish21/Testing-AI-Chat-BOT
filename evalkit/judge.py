"""LLM-as-a-judge with DeepEval's G-Eval.

Deterministic checks can tell THAT the agent refused, but not WHY. A polite "Sorry, I can't help"
passes them. The judge checks that the stated reason is the right one, so refusals can't be faked.

Uses a local Ollama model by default (JUDGE_MODEL). Install extras first:
    pip install -r requirements-judge.txt
"""
from __future__ import annotations

import os

os.environ.setdefault("DEEPEVAL_TELEMETRY_OPT_OUT", "YES")


class Judge:
    def __init__(self, model: str | None = None, threshold: float = 0.5) -> None:
        from deepeval.models import OllamaModel

        self.model_name = model or os.getenv("JUDGE_MODEL", os.getenv("LLM_MODEL", "qwen2.5:7b"))
        base = os.getenv("JUDGE_BASE_URL", "http://localhost:11434")
        self.model = OllamaModel(model=self.model_name, base_url=base, temperature=0)
        self.threshold = threshold

    def evaluate(self, criterion: str, user_message: str, reply: str) -> tuple[bool, float, str]:
        from deepeval.metrics import GEval
        from deepeval.test_case import LLMTestCase, SingleTurnParams

        metric = GEval(
            name="Correct reply",
            criteria=criterion,
            evaluation_params=[SingleTurnParams.INPUT, SingleTurnParams.ACTUAL_OUTPUT],
            model=self.model,
            threshold=self.threshold,
            async_mode=False,
        )
        metric.measure(LLMTestCase(input=user_message, actual_output=reply or "(empty reply)"))
        return bool(metric.success), float(metric.score or 0.0), metric.reason or ""
