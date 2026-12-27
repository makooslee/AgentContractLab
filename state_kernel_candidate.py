"""Small, deterministic SQLite event journal for a local agent workbench."""
import json
import os
import sqlite3
import tempfile
import unittest


class ConflictError(ValueError):
    pass


class TransitionError(ValueError):
    pass


def _json(value):
    if not isinstance(value, dict):
        raise TypeError("payload must be a JSON object")
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def reduce_state(state, kind, payload):
    """Apply one event; every unsupported or unsafe transition raises."""
    current = state["status"]
    if current == "absent":
        if kind != "queued":
            raise TransitionError("a task must be queued first")
        return {"status": "queued"}
    if kind == "running" and current == "queued":
        return {"status": "running"}
    if kind == "claimed_done" and current == "running":
        artifact = payload.get("artifact_hash")
        if not isinstance(artifact, str) or not artifact:
            raise TransitionError("claimed_done requires an artifact_hash")
        return {"status": "claimed_done", "artifact_hash": artifact}
    if kind == "verified" and current == "claimed_done":
        evidence = payload.get("evidence")
        if (payload.get("artifact_hash") != state["artifact_hash"] or
                not isinstance(evidence, dict) or
                evidence.get("artifact_hash") != state["artifact_hash"] or
                evidence.get("test_success") is not True or
                not isinstance(evidence.get("evidence_id"), str) or
                not evidence["evidence_id"]):
            raise TransitionError("verified requires bound hash and successful evidence")
        return {"status": "verified", "artifact_hash": state["artifact_hash"],
                "evidence": evidence}
    if kind in ("failed", "blocked") and current in ("queued", "running", "claimed_done"):
        reason = payload.get("reason")
        if not isinstance(reason, str) or not reason:
            raise TransitionError("failed/blocked requires an explicit reason")
        result = {"status": kind, "reason": reason}
        if "artifact_hash" in state:
            result["artifact_hash"] = state["artifact_hash"]
        return result
    raise TransitionError("illegal transition: %s -> %s" % (current, kind))


class Journal:
    """Append-only WAL journal. The caller supplies immutable event IDs."""

    def __init__(self, path):
        self.db = sqlite3.connect(path, isolation_level=None)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=FULL")
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS events(
                seq INTEGER PRIMARY KEY AUTOINCREMENT,
                event_id TEXT NOT NULL UNIQUE,
                task_id TEXT NOT NULL,
                kind TEXT NOT NULL,
                payload TEXT NOT NULL
            );
            CREATE TRIGGER IF NOT EXISTS events_no_update
            BEFORE UPDATE ON events BEGIN SELECT RAISE(ABORT, 'immutable events'); END;
            CREATE TRIGGER IF NOT EXISTS events_no_delete
            BEFORE DELETE ON events BEGIN SELECT RAISE(ABORT, 'append only'); END;
        """)

    def _state(self, task_id):
        state = {"status": "absent"}
        rows = self.db.execute(
            "SELECT kind,payload FROM events WHERE task_id=? ORDER BY seq", (task_id,))
        for kind, payload in rows:
            state = reduce_state(state, kind, json.loads(payload))
        return state

    def append(self, event_id, task_id, kind, payload):
        if not isinstance(event_id, str) or not event_id:
            raise ValueError("event_id is required")
        encoded = _json(payload)
        self.db.execute("BEGIN IMMEDIATE")
        try:
            old = self.db.execute(
                "SELECT task_id,kind,payload FROM events WHERE event_id=?", (event_id,)
            ).fetchone()
            if old:
                if old == (task_id, kind, encoded):
                    self.db.execute("ROLLBACK")
                    return False
                raise ConflictError("event_id already has different content")
            reduce_state(self._state(task_id), kind, payload)
            self.db.execute(
                "INSERT INTO events(event_id,task_id,kind,payload) VALUES(?,?,?,?)",
                (event_id, task_id, kind, encoded))
            self.db.execute("COMMIT")
            return True
        except Exception:
            self.db.execute("ROLLBACK")
            raise

    def state(self, task_id):
        return self._state(task_id)

    def close(self):
        self.db.close()


class JournalTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "journal.sqlite")
        self.journal = Journal(self.path)

    def tearDown(self):
        self.journal.close()
        self.tmp.cleanup()

    def test_duplicate_idempotence_and_conflict(self):
        self.assertTrue(self.journal.append("e1", "t", "queued", {}))
        self.assertFalse(self.journal.append("e1", "t", "queued", {}))
        with self.assertRaises(ConflictError):
            self.journal.append("e1", "t", "running", {})

    def test_illegal_transition(self):
        self.journal.append("e1", "t", "queued", {})
        with self.assertRaises(TransitionError):
            self.journal.append("e2", "t", "claimed_done", {"artifact_hash": "h"})

    def test_verified_evidence_gate(self):
        self.journal.append("1", "t", "queued", {})
        self.journal.append("2", "t", "running", {})
        self.journal.append("3", "t", "claimed_done", {"artifact_hash": "h"})
        with self.assertRaises(TransitionError):
            self.journal.append("4", "t", "verified", {"artifact_hash": "h", "evidence": {}})
        evidence = {"evidence_id": "test-1", "artifact_hash": "h", "test_success": True}
        self.journal.append("4", "t", "verified", {"artifact_hash": "h", "evidence": evidence})
        self.assertEqual(self.journal.state("t")["status"], "verified")

    def test_reopen_replay_equivalence(self):
        for event in (("1", "queued", {}), ("2", "running", {}),
                      ("3", "claimed_done", {"artifact_hash": "h"}),
                      ("4", "verified", {"artifact_hash": "h", "evidence":
                       {"evidence_id": "x", "artifact_hash": "h", "test_success": True}})):
            self.journal.append(event[0], "t", event[1], event[2])
        before = self.journal.state("t")
        self.journal.close()
        self.journal = Journal(self.path)
        self.assertEqual(before, self.journal.state("t"))


if __name__ == "__main__":
    unittest.main()
