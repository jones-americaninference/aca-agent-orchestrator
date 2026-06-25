from app.models.task import Task, TaskStatus
from app.services.task_store import TaskStore


def test_task_store_crud(tmp_path):
    store = TaskStore(str(tmp_path / "t.db"))
    task = Task(repo="o/r", issue_number=3)
    store.create(task)

    got = store.get(task.id)
    assert got is not None
    assert got.repo == "o/r"
    assert got.status == TaskStatus.QUEUED

    task.status = TaskStatus.CODING
    store.save(task)
    assert store.get(task.id).status == TaskStatus.CODING

    assert len(store.list()) == 1
    assert store.get("does-not-exist") is None
