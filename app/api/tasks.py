"""Long-running work (fetching jobs, AI scoring, reading a CV) in background threads."""
import threading
import time
import traceback
import uuid
from dataclasses import dataclass, field
from typing import Any, Callable


@dataclass
class Task:
    id: str
    kind: str
    state: str = "running"
    done: int = 0
    total: int = 0
    label: str = ""
    result: Any = None
    error: str | None = None
    started: float = field(default_factory=time.time)
    finished: float | None = None
    stop_requested: bool = False

    def progress(self, done: int, total: int, label: str = "") -> None:
        self.done, self.total, self.label = done, total, label

    def as_dict(self) -> dict:
        elapsed = (self.finished or time.time()) - self.started
        return {"id": self.id, "kind": self.kind, "state": self.state, "done": self.done, "total": self.total,
                "label": self.label, "result": self.result, "error": self.error, "elapsed": round(elapsed, 1)}


class TaskManager:
    def __init__(self):
        self._tasks: dict[str, Task] = {}
        self._lock = threading.Lock()

    def start(self, kind: str, work: Callable[[Task], Any]) -> Task:
        with self._lock:
            running = self.running(kind)
            if running:
                return running
            task = Task(id=uuid.uuid4().hex[:12], kind=kind)
            self._tasks[task.id] = task
            finished = [t for t in self._tasks.values() if t.state != "running"]
            for old in sorted(finished, key=lambda t: t.started)[:-20]:
                self._tasks.pop(old.id, None)

        def run():
            try:
                task.result = work(task)
                task.state = "stopped" if task.stop_requested else "done"
            except Exception as exc:
                task.state, task.error = "error", str(exc) or exc.__class__.__name__
                traceback.print_exc()
            finally:
                task.finished = time.time()

        threading.Thread(target=run, name=f"task-{kind}", daemon=True).start()
        return task

    def get(self, task_id: str) -> Task | None:
        return self._tasks.get(task_id)

    def running(self, kind: str | None = None) -> Task | None:
        for task in self._tasks.values():
            if task.state == "running" and (kind is None or task.kind == kind):
                return task
        return None

    def latest(self, kind: str) -> Task | None:
        tasks = [t for t in self._tasks.values() if t.kind == kind]
        return max(tasks, key=lambda t: t.started) if tasks else None


tasks = TaskManager()
