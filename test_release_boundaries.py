import hashlib, pathlib, secrets, tempfile, unittest
from artifact_snapshot import SnapshotStore
from integrated_kernel_candidate import Controller, fixture_argv, command_hash, run_fixture_check
from evidence_gate import issue_receipt

class ReleaseBoundaries(unittest.TestCase):
    def test_identity_rejected_before_queue_or_receipt(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = pathlib.Path(tmp)/"events.sqlite"
            key = secrets.token_bytes(32)
            for bad in ("", "x"*257, 4):
                with self.assertRaises(ValueError): Controller(db, run_id=bad, key=key)
            c=Controller(db, run_id="valid", key=key)
            try:
                for bad in ("", "x"*257, 4):
                    with self.assertRaises(ValueError): c.claim(bad, "owner")
                    with self.assertRaises(ValueError): c.claim("task", bad)
                self.assertEqual(c.db.execute("select count(*) from task_lease").fetchone()[0],0)
            finally: c.close()
    def test_path_contract_is_bound_to_sealed_artifact(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=pathlib.Path(tmp); source=root/"source.txt"; source.write_bytes(b"AGENTLAB: fixture")
            store=SnapshotStore(root/"sealed"); key=secrets.token_bytes(32)
            c=Controller(root/"journal.sqlite", run_id="run", key=key)
            try:
                digest=store.seal(source); sealed=store.path_for(digest)
                wrong=c.claim("wrong","controller"); right=c.claim("right","controller")
                for lease,path in ((wrong,source),(right,sealed)):
                    c.append(lease,lease.task_id+"-q","queued",{"command_hash":command_hash(fixture_argv(path))})
                    c.append(lease,lease.task_id+"-r","running",{})
                    c.append(lease,lease.task_id+"-c","claimed_done",{"artifact_hash":digest})
                for lease,expected in ((wrong,False),(right,True)):
                    receipt=run_fixture_check(sealed,run_id="run",task_id=lease.task_id,key=key)
                    self.assertEqual(c.verify(lease,lease.task_id+"-v",receipt,artifact_path=sealed),expected)
            finally: c.close();store.close()
    def test_legacy_fixture_no_default_key(self):
        with self.assertRaises(TypeError): issue_receipt("r","t","cmd","hash","hash",0,"nonce")

if __name__=="__main__": unittest.main()
