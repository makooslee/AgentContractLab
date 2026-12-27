"""Immutable run graph, with verified-only dependency admission.
No provider calls or automatic execution. The graph is owned by the controller.
"""
from graphlib import TopologicalSorter, CycleError
import json
from integrated_kernel_candidate import Controller
from state_kernel_candidate import TransitionError, ConflictError


def normalize(graph):
    if not isinstance(graph, dict) or not graph or len(graph) > 1000:
        raise ValueError("bounded nonempty graph required")
    for task, deps in graph.items():
        if not isinstance(task, str) or not task or not isinstance(deps, (list, tuple)):
            raise ValueError("invalid task definition")
        if any(not isinstance(d, str) or d not in graph for d in deps) or len(set(deps)) != len(deps):
            raise ValueError("missing or duplicate dependency")
    normalized = {task: sorted(graph[task]) for task in sorted(graph)}
    try:
        order = tuple(TopologicalSorter(normalized).static_order())
    except CycleError as ex:
        raise ValueError("dependency cycle") from ex
    return normalized, order


class DependencyController(Controller):
    def __init__(self, path, *, run_id, key, graph, **kwargs):
        self.graph, self.order = normalize(graph)
        encoded = json.dumps(self.graph, separators=(",", ":"), sort_keys=True)
        super().__init__(path, run_id=run_id, key=key, **kwargs)
        try:
            self.db.executescript("""
                CREATE TABLE IF NOT EXISTS run_graph(run_id TEXT PRIMARY KEY, graph TEXT NOT NULL);
                CREATE TRIGGER IF NOT EXISTS graph_no_update BEFORE UPDATE ON run_graph BEGIN SELECT RAISE(ABORT,'immutable graph'); END;
                CREATE TRIGGER IF NOT EXISTS graph_no_delete BEFORE DELETE ON run_graph BEGIN SELECT RAISE(ABORT,'immutable graph'); END;
            """)
            self.db.execute("BEGIN IMMEDIATE")
            row = self.db.execute("SELECT graph FROM run_graph WHERE run_id=?", (run_id,)).fetchone()
            if row is None:
                # Do not retroactively apply a dependency graph to an existing run.
                for (ref,) in self.db.execute("SELECT DISTINCT task_id FROM events"):
                    if json.loads(ref)[0] == run_id:
                        raise ConflictError("existing task without graph")
                self.db.execute("INSERT INTO run_graph VALUES(?,?)", (run_id, encoded))
            elif row[0] != encoded:
                raise ConflictError("run graph is immutable")
            self.db.execute("COMMIT")
        except BaseException:
            if self.db.in_transaction:
                self.db.execute("ROLLBACK")
            self.close()
            raise
        # Replace mutable input with read-only normalized dependencies.
        from types import MappingProxyType
        self.graph = MappingProxyType({task: tuple(deps) for task, deps in self.graph.items()})

    def _member(self, task):
        if task not in self.graph:
            raise TransitionError("unknown graph task")

    def claim(self, task, owner, ttl=60):
        self._member(task)
        return super().claim(task, owner, ttl)

    def append(self, lease, event_id, kind, payload):
        task = lease.task_id
        self._member(task)
        if kind == "running":
            # verified is terminal and append-only, so this condition cannot
            # turn false between this read and the parent's fenced transaction.
            if any(self.state(dep)["status"] != "verified" for dep in self.graph[task]):
                raise TransitionError("dependencies not independently verified")
        return super().append(lease, event_id, kind, payload)

    def verify(self, lease, event_id, receipt, *, artifact_path):
        self._member(lease.task_id)
        return super().verify(lease, event_id, receipt, artifact_path=artifact_path)

    def overview(self):
        states = {task: self.state(task)["status"] for task in self.order}
        rows = {}
        for task in self.order:
            waiting = [dep for dep in self.graph[task] if states[dep] != "verified"]
            blocked = [dep for dep in waiting if states[dep] in ("failed", "blocked") or rows[dep]["blocked_by"]]
            rows[task] = {"state": states[task], "waiting_for": waiting, "blocked_by": blocked,
                          "ready": states[task] == "queued" and not waiting}
        return rows
