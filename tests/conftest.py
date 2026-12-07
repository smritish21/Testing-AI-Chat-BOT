import pytest

from evalkit.tasks import load_tasks
from shopbot.store import Store


@pytest.fixture
def store():
    return Store()


@pytest.fixture(scope="session")
def tasks():
    return load_tasks()


@pytest.fixture(scope="session")
def task_by_id(tasks):
    return {t.id: t for t in tasks}
