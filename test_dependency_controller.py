import tempfile
import unittest
from pathlib import Path
from dependency_controller import DependencyController, normalize
from integrated_kernel_candidate import Controller, command_hash, fixture_argv, run_fixture_check, _hash
from state_kernel_candidate import TransitionError, ConflictError

class GraphTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name)
        self.graph = {"plan": [], "build": ["plan"], "review": ["build"], "docs": ["plan"]}
        self.key = b"k" * 32
        self.c = self.open()
    def open(self):
        return DependencyController(self.path / "journal", run_id="r", key=self.key, graph=self.graph)
    def tearDown(self):
        self.c.close()
        self.temp.cleanup()
    def queue(self, task):
        p = self.path / task
        p.write_text("AGENTLAB: " + task)
        l = self.c.claim(task, "worker")
        self.c.append(l, task + ":q", "queued", {"command_hash": command_hash(fixture_argv(p))})
        return p, l
    def complete(self, p, l):
        self.c.append(l,l.task_id + ":r","running",{})
        self.c.append(l,l.task_id + ":c","claimed_done",{"artifact_hash":_hash(p.read_bytes())})
        receipt=run_fixture_check(p,run_id="r",task_id=l.task_id,key=self.key)
        self.assertTrue(self.c.verify(l,l.task_id + ":v",receipt,artifact_path=p))
    def test_invalid(self):
        for graph in ({"a":["a"]},{"a":["b"],"b":["a"]},{"a":["missing"]},{"a":[], "b":["a","a"]}):
            with self.assertRaises(ValueError):normalize(graph)
    def test_fork_join_and_restart(self):
        a=self.queue("plan"); b=self.queue("build"); d=self.queue("docs"); r=self.queue("review")
        with self.assertRaises(TransitionError):self.c.append(b[1],"attempt","running",{})
        self.assertEqual([k for k,v in self.c.overview().items() if v["ready"]],["plan"])
        self.complete(*a)
        self.assertEqual(set(k for k,v in self.c.overview().items() if v["ready"]),{"build","docs"})
        self.complete(*b)
        self.c.close();self.c=self.open()
        self.assertTrue(self.c.overview()["review"]["ready"])
        self.complete(*r);self.complete(*d)
        self.assertTrue(all(v["state"]=="verified" for v in self.c.overview().values()))
    def test_failure_propagation(self):
        a=self.queue("plan"); self.queue("build"); self.queue("docs"); self.queue("review")
        self.c.append(a[1],"plan:blocked","blocked",{"reason":"controlled failure"})
        rows=self.c.overview()
        self.assertEqual(rows["review"]["blocked_by"],["build"])
        self.assertFalse(any(v["ready"] for v in rows.values()))
    def test_no_retroactive_graph(self):
        c=Controller(self.path/"legacy",run_id="r",key=self.key)
        lease=c.claim("old","worker")
        c.append(lease,"old:q","queued",{"command_hash":"a"*64})
        c.close()
        with self.assertRaises(ConflictError):
            DependencyController(self.path/"legacy",run_id="r",key=self.key,graph={"new":[]})
    def test_graph_cannot_change(self):
        self.queue("plan")
        with self.assertRaises(ConflictError):
            DependencyController(self.path/"journal",run_id="r",key=self.key,graph={"plan":[]})
        with self.assertRaises(TransitionError):self.c.claim("unknown","worker")

if __name__=="__main__":unittest.main()
