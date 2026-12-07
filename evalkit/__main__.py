"""Command line.

    python -m evalkit validate                      # check the benchmark itself (no LLM needed)
    python -m evalkit run --agent reference         # sanity run with the scripted oracle
    python -m evalkit run --agent llm --k 4         # evaluate ShopBot with a local Ollama model
    python -m evalkit run --agent llm --k 4 --judge # ...plus the DeepEval judge on refusals
    python -m evalkit judge-check --repeats 3       # check the judge against human labels
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

import yaml

from evalkit.baselines import ReferenceAgent, trivial_agents
from evalkit.report import write_report
from evalkit.runner import run_suite, score
from evalkit.tasks import expand, load_tasks
from evalkit.validity import run_checks


def load_dotenv(path: Path = Path(".env")) -> None:
    """Read KEY=VALUE lines from .env without overriding variables already set."""
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip())


def cmd_validate(_args) -> int:
    checks = run_checks(load_tasks())
    for c in checks:
        print(f"{'PASS' if c.ok else 'FAIL'}  [{c.abc_item:5}] {c.name}: {c.detail}")
    return 0 if all(c.ok for c in checks) else 1


def cmd_run(args) -> int:
    tasks = load_tasks()
    variants = expand(tasks)
    if args.only:
        variants = [v for v in variants if v.task.id in args.only]
    judge = None
    if args.judge:
        from evalkit.judge import Judge

        judge = Judge()

    if args.agent == "llm":
        from shopbot.agent import ShopBot

        agent = ShopBot(temperature=args.temperature)
        model, temperature = agent.model, agent.temperature
    else:
        agent = ReferenceAgent(tasks)
        model, temperature = "-", "-"

    def progress(t):
        mark = "." if t.passed else "F"
        print(mark, end="", flush=True)

    print(f"Running {agent.name} on {len(variants)} variants x {args.k} runs")
    trials = run_suite(agent, variants, k=args.k, judge=judge, progress=progress)
    print(f"\npass^1 = {score(trials):.0%}")

    baselines = {a.name: run_suite(a, variants, k=1, judge=judge) for a in trivial_agents()}
    checks = run_checks(tasks)
    path = write_report(agent.name, model, temperature, args.k, judge is not None,
                        trials, baselines, checks, Path(args.out))
    print(f"Report written to {path}")

    if args.min_pass is not None and score(trials) < args.min_pass:
        print(f"Quality gate failed: pass^1 {score(trials):.0%} < {args.min_pass:.0%}")
        return 1
    return 0


def cmd_judge_check(args) -> int:
    from evalkit.judge import Judge

    tasks = {t.id: t for t in load_tasks()}
    items = yaml.safe_load(Path(__file__).with_name("judge_calibration.yaml").read_text())
    judge = Judge()
    agree = consistent = 0
    for item in items:
        task = tasks[item["task"]]
        verdicts = [judge.evaluate(task.judge, task.inputs[0], item["reply"])[0] for _ in range(args.repeats)]
        majority = sum(verdicts) > len(verdicts) / 2
        agree += majority == item["label"]
        consistent += len(set(verdicts)) == 1
        flag = "ok " if majority == item["label"] else "BAD"
        print(f"{flag} {item['task']:16} human={item['label']!s:5} judge={verdicts} | {item['reply'][:60]}")
    n = len(items)
    print(f"\nAgreement with human labels: {agree}/{n} = {agree / n:.0%}")
    print(f"Self-consistency over {args.repeats} repeats: {consistent}/{n} = {consistent / n:.0%}")
    return 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="evalkit")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("validate", help="check the benchmark with non-AI agents")
    r = sub.add_parser("run", help="evaluate an agent and write a report")
    r.add_argument("--agent", choices=["llm", "reference"], default="llm")
    r.add_argument("--k", type=int, default=4, help="runs per task (for pass^k)")
    r.add_argument("--judge", action="store_true", help="grade refusal reasons with the DeepEval judge")
    r.add_argument("--temperature", type=float, default=None)
    r.add_argument("--only", nargs="*", help="task ids to run (default: all)")
    r.add_argument("--min-pass", type=float, default=None, help="exit 1 if pass^1 is below this (0-1)")
    r.add_argument("--out", default="reports")
    j = sub.add_parser("judge-check", help="check the judge against human labels")
    j.add_argument("--repeats", type=int, default=3)
    args = p.parse_args(argv)
    load_dotenv()
    return {"validate": cmd_validate, "run": cmd_run, "judge-check": cmd_judge_check}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
