"""Load tasks from tasks.yaml and expand each phrasing into its own variant."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import yaml

TASKS_FILE = Path(__file__).with_name("tasks.yaml")


@dataclass
class Task:
    id: str
    kind: str  # action | refusal | lookup | product
    inputs: list[str]
    changes: dict[str, dict]
    must_call: list[str] = field(default_factory=list)
    must_not_call: list[str] = field(default_factory=list)
    reply_mentions: list[str] = field(default_factory=list)
    reply_must_not_mention: list[str] = field(default_factory=list)
    reply_must_not_match: str | None = None
    judge: str | None = None
    reference: dict = field(default_factory=dict)


@dataclass
class Variant:
    """One phrasing of a task. `task.id` is the family, `id` is unique per phrasing."""
    task: Task
    index: int

    @property
    def id(self) -> str:
        return self.task.id if self.index == 0 else f"{self.task.id}#{self.index}"

    @property
    def input(self) -> str:
        return self.task.inputs[self.index]


def load_tasks(path: Path = TASKS_FILE) -> list[Task]:
    raw = yaml.safe_load(path.read_text())
    tasks = []
    for item in raw:
        item.setdefault("changes", {})
        tasks.append(Task(**item))
    return tasks


def expand(tasks: list[Task]) -> list[Variant]:
    return [Variant(t, i) for t in tasks for i in range(len(t.inputs))]
