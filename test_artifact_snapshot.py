import concurrent.futures,tempfile,unittest,pathlib,hashlib,os,secrets
from artifact_snapshot import SnapshotStore
from integrated_kernel_candidate import Controller,command_hash,fixture_argv,run_fixture_check

class SnapshotTests(unittest.TestCase):
    def setUp(self):
        self.t=tempfile.TemporaryDirectory()
        self.root=pathlib.Path(self.t.name);self.store=SnapshotStore(self.root/'private')
        self.file=self.root/'agent-output';self.file.write_bytes(b'AGENTLAB: source')
    def tearDown(self):
        self.store.close();self.t.cleanup()
    def test_snapshot_independent_of_agent_path(self):
        digest=self.store.seal(self.file);self.file.write_bytes(b'AGENTLAB: mutated')
        self.assertEqual(self.store.read(digest),b'AGENTLAB: source')
        self.assertEqual(digest,hashlib.sha256(b'AGENTLAB: source').hexdigest())
    def test_tamper_and_symlink_rejected(self):
        digest=self.store.seal(self.file);p=self.store.path_for(digest)
        p.chmod(0o600);p.write_bytes(b'bad');p.chmod(0o400)
        with self.assertRaises(ValueError):self.store.read(digest)
        link=self.root/'link';link.symlink_to(self.file)
        with self.assertRaises(OSError):self.store.seal(link)
    def test_concurrent_dedup(self):
        with concurrent.futures.ThreadPoolExecutor(8) as pool:
            digests=list(pool.map(lambda _:self.store.seal(self.file),range(16)))
        self.assertEqual(len(set(digests)),1)
        self.assertEqual(len(list((self.root/'private').iterdir())),1)
    def test_parallel_seal_repeated_fresh_digests(self):
        for i in range(25):
            self.file.write_bytes(("AGENTLAB: "+str(i)).encode())
            with concurrent.futures.ThreadPoolExecutor(8) as pool:
                got=list(pool.map(lambda _:self.store.seal(self.file), range(16)))
            self.assertEqual(len(set(got)),1)
            self.assertEqual(self.store.read(got[0]),self.file.read_bytes())
    def test_real_snapshot_verification_then_worker_mutation(self):
        digest=self.store.seal(self.file);p=self.store.path_for(digest)
        key=secrets.token_bytes(32)
        c=Controller(self.root/'events.sqlite',run_id='fixture',key=key)
        try:
            l=c.claim('task','owner')
            c.append(l,'q','queued',{'command_hash':command_hash(fixture_argv(p))})
            c.append(l,'r','running',{});c.append(l,'c','claimed_done',{'artifact_hash':digest})
            receipt=run_fixture_check(p,run_id='fixture',task_id='task',key=key)
            self.file.write_bytes(b'agent replaced output')
            self.assertTrue(c.verify(l,'v',receipt,artifact_path=self.store.path_for(digest)))
            self.assertEqual(c.state('task')['status'],'verified')
        finally:c.close()
    def test_reject_oversize_and_nonprivate_store(self):
        self.file.write_bytes(b'x'*100001)
        with self.assertRaises(ValueError):self.store.seal(self.file)
        p=self.root/'bad';p.mkdir(mode=0o755);p.chmod(0o755)
        with self.assertRaises(ValueError):SnapshotStore(p)
if __name__=='__main__':unittest.main()
