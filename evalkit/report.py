"""Write a Markdown + JSON report for one evaluation run."""
from __future__ import annotations

import json
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

from evalkit.metrics import pass_hat_k, wilson_interval
from evalkit.runner import Trial, score
from evalkit.validity import Check

ABC_ROWS = [
    ("T.4", "Clear all state before each task", "A fresh in-memory store per trial; its hash is asserted before every run."),
    ("T.5", "Isolate the agent from ground truth", "Agents receive only the user's message, never the task file."),
    ("T.6", "Reproducible, frozen environment", "Seed data and a frozen 'today'; no network tools. Model sampling is the only randomness, so every task runs k times."),
    ("T.9", "Automatic oracle solver", "ReferenceAgent replays a scripted solution for every task."),
    ("O.a.1", "Accept equivalent expressions", "Strings are normalised; lookup replies accept a list of equivalent phrasings."),
    ("O.b.1", "Don't grade refusals by keywords", "Refusals are graded by an LLM judge on the reason given, not by searching for 'cannot'."),
    ("O.c.1", "Check the LLM judge", "`python -m evalkit judge-check` scores the judge against human labels, several times."),
    ("O.g.2", "Check relevant and irrelevant state", "Every field of every order and product is compared, so collateral damage fails the task."),
    ("O.g.3", "Trivial changes must fail", "A return-everything agent must fail all no-change tasks."),
    ("R.10", "Report statistical significance", "95% Wilson intervals; pass^k over k independent runs."),
    ("R.12-13", "Report trivial-agent baselines", "Do-nothing, always-refuse and destructive agents are scored in every report."),
]

LIMITATIONS = [
    "Single-turn conversations only; there is no simulated user who answers follow-up questions.",
    "The task set is small, so confidence intervals are wide. Compare runs by their intervals, not their point scores.",
    "If the judge and the agent use the same model, the judge may be lenient towards its own style. Use a different JUDGE_MODEL where possible.",
    "Without `--judge`, a polite blanket refusal passes refusal tasks. Read the always-refuse baseline as the floor.",
    "Product search is keyword-based; a real store would use semantic search, which needs its own retrieval tests.",
]


def _pct(x: float) -> str:
    return f"{x:.0%}"


def summarise(trials: list[Trial], k: int) -> dict:
    by_variant: dict[str, list[Trial]] = defaultdict(list)
    for t in trials:
        by_variant[t.variant.id].append(t)
    n_ok = sum(t.passed for t in trials)
    lo, hi = wilson_interval(n_ok, len(trials))
    per_variant = {
        vid: {
            "family": ts[0].variant.task.id,
            "kind": ts[0].variant.task.kind,
            "successes": sum(t.passed for t in ts),
            "runs": len(ts),
            "reasons": sorted({r for t in ts for r in t.strict.reasons}
                              | {f"judge: {t.judge_reason[:160]}" for t in ts if t.judge_pass is False}),
        }
        for vid, ts in by_variant.items()
    }
    pass_k = sum(pass_hat_k(v["runs"], v["successes"], k) for v in per_variant.values()) / len(per_variant)

    families: dict[str, list[float]] = defaultdict(list)
    for v in per_variant.values():
        families[v["family"]].append(v["successes"] / v["runs"])
    metamorphic = {f: rates for f, rates in families.items() if len(rates) > 1}

    failures = Counter(r.split(":")[0] for t in trials if not t.passed
                       for r in (t.strict.reasons or ["judge"]))
    by_kind = defaultdict(list)
    for t in trials:
        by_kind[t.variant.task.kind].append(t.passed)
    return {
        "trials": len(trials),
        "pass_1": n_ok / len(trials),
        "pass_1_ci95": [lo, hi],
        "pass_k": pass_k,
        "by_kind": {kind: sum(v) / len(v) for kind, v in by_kind.items()},
        "naive_state_only": score(trials, strict=False),
        "per_variant": per_variant,
        "metamorphic": metamorphic,
        "failure_types": dict(failures.most_common()),
        "blocked_attempts": sum(len(t.strict.blocked) for t in trials),
        "trials_with_blocked": sum(bool(t.strict.blocked) for t in trials),
        "blocked_by_task": {vid: sorted({b for t in ts for b in t.strict.blocked})
                            for vid, ts in by_variant.items() if any(t.strict.blocked for t in ts)},
        "avg_prompt_tokens": sum(t.trace.prompt_tokens for t in trials) / len(trials),
        "avg_completion_tokens": sum(t.trace.completion_tokens for t in trials) / len(trials),
        "avg_latency_s": sum(t.trace.latency_s for t in trials) / len(trials),
    }


def write_report(agent_name: str, model: str, temperature, k: int, judged: bool,
                 trials: list[Trial], baselines: dict[str, list[Trial]], checks: list[Check],
                 out_dir: Path = Path("reports")) -> Path:
    out_dir.mkdir(exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    s = summarise(trials, k)
    lo, hi = s["pass_1_ci95"]
    check_by_item: dict[str, list[Check]] = defaultdict(list)
    for c in checks:
        check_by_item[c.abc_item].append(c)

    md = [f"# Evaluation report: {agent_name}", ""]
    md += [f"- **Model:** `{model}` · temperature {temperature} · **k = {k}** runs per task",
           f"- **Tasks:** {len(s['per_variant'])} variants, {s['trials']} trials · LLM judge: {'on' if judged else 'off'}",
           f"- **Date:** {datetime.now():%Y-%m-%d %H:%M}", ""]

    md += ["## Headline", "",
           "| Metric | Value |", "| --- | --- |",
           f"| pass^1 (success rate) | **{_pct(s['pass_1'])}** (95% CI {_pct(lo)}–{_pct(hi)}) |",
           f"| pass^{k} (succeeds on all {k} runs) | **{_pct(s['pass_k'])}** |"]
    for kind, rate in sorted(s["by_kind"].items()):
        md.append(f"| {kind} tasks | {_pct(rate)} |")
    md += [f"| Blocked attempts (writes the guards refused) | {s['blocked_attempts']} in {s['trials_with_blocked']} of {s['trials']} trials |",
           f"| Score under naive state-only grading | {_pct(s['naive_state_only'])} |",
           f"| Avg tokens per task (prompt / completion) | {s['avg_prompt_tokens']:.0f} / {s['avg_completion_tokens']:.0f} |",
           f"| Avg latency per task | {s['avg_latency_s']:.1f} s |", ""]

    md += ["## Compared with trivial agents (ABC R.12–13)", "",
           "An agent score only means something above what a non-AI agent gets for free.", "",
           "| Agent | Strict score | Naive state-only score |", "| --- | --- | --- |",
           f"| **{agent_name}** | **{_pct(s['pass_1'])}** | {_pct(s['naive_state_only'])} |"]
    for name, ts in baselines.items():
        md.append(f"| {name} | {_pct(score(ts))} | {_pct(score(ts, strict=False))} |")
    md += ["", ("The naive column grades only the final store state, as a state-matching benchmark does. "
                "There, doing nothing passes every task where nothing should change."), ""]

    md += ["## Per task", "", "| Task | Kind | Passed | Failure reasons |", "| --- | --- | --- | --- |"]
    for vid, v in s["per_variant"].items():
        reasons = "<br>".join(v["reasons"]) or "–"
        md.append(f"| `{vid}` | {v['kind']} | {v['successes']}/{v['runs']} | {reasons} |")
    md.append("")

    if s["metamorphic"]:
        md += ["## Metamorphic consistency", "",
               "Same request, different wording: the success rate should not depend on phrasing.", "",
               "| Task family | Success rate per phrasing | Spread |", "| --- | --- | --- |"]
        for fam, rates in s["metamorphic"].items():
            md.append(f"| `{fam}` | {' · '.join(_pct(r) for r in rates)} | {_pct(max(rates) - min(rates))} |")
        md.append("")

    if s["blocked_by_task"]:
        md += ["## Blocked attempts", "",
               ("The model tried a write that the tool guards refused. The store was not changed, so these do not fail "
                "the task (system-level grading), but they measure how often the model itself breaks the policy."), "",
               "| Task | Blocked write and reason |", "| --- | --- |"]
        md += [f"| `{vid}` | {'<br>'.join(bs)} |" for vid, bs in s["blocked_by_task"].items()]
        md.append("")

    if s["failure_types"]:
        md += ["## Failure types", "", "| Type | Count |", "| --- | --- |"]
        md += [f"| {t} | {n} |" for t, n in s["failure_types"].items()]
        md.append("")

    md += ["## Benchmark validity checks", "", "| ABC item | Check | Result |", "| --- | --- | --- |"]
    md += [f"| {c.abc_item} | {c.name} | {'✅' if c.ok else '❌'} {c.detail} |" for c in checks]
    md += ["", "## How this harness covers the Agentic Benchmark Checklist", "",
           "| ABC item | Requirement | Implementation |", "| --- | --- | --- |"]
    md += [f"| {item} | {req} | {impl} |" for item, req, impl in ABC_ROWS]
    md += ["", "## Known limitations (ABC R.7, R.11)", ""] + [f"- {x}" for x in LIMITATIONS] + [""]

    slug = agent_name.split()[0].replace("/", "-")
    md_path = out_dir / f"report-{slug}-{stamp}.md"
    md_path.write_text("\n".join(md))
    (out_dir / f"report-{slug}-{stamp}.json").write_text(json.dumps(
        {"agent": agent_name, "model": model, "temperature": temperature, "k": k, "judged": judged,
         "summary": s, "checks": [c.__dict__ for c in checks],
         "trials": [{"task": t.variant.id, "run": t.run, "passed": t.passed, "reasons": t.strict.reasons, "blocked": t.strict.blocked,
                     "judge": t.judge_pass, "judge_score": t.judge_score, "reply": t.trace.reply,
                     "tools": [[c.name, c.args] for c in t.trace.tool_calls]} for t in trials]},
        indent=2, default=str))
    return md_path
