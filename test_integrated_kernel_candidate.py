import hashlib,tempfile,pathlib,secrets,unittest,sqlite3
from integrated_kernel_candidate import Controller,run_fixture_check,fixture_argv,command_hash
from state_kernel_candidate import TransitionError
from secure_receipts_candidate import issue

class IntegrationTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=pathlib.Path(self.temp.name)
        self.file=self.root/'fixture.txt'; self.file.write_bytes(b'AGENTLAB: fixture output')
        self.db=self.root/'events.sqlite';self.key=secrets.token_bytes(32);self.now=100
        self.c=Controller(self.db,run_id='run',key=self.key,clock=lambda:self.now)
        self.l=self.c.claim('task','controller')
        self.digest=hashlib.sha256(self.file.read_bytes()).hexdigest()
        self.c.append(self.l,'q','queued',{'command_hash':command_hash(fixture_argv(self.file))})
        self.c.append(self.l,'r','running',{})
        self.c.append(self.l,'c','claimed_done',{'artifact_hash':self.digest})
    def tearDown(self):self.c.close();self.temp.cleanup()
    def receipt(self):return run_fixture_check(self.file,run_id='run',task_id='task',key=self.key)
    def test_real_subprocess_and_restart(self):
        r=self.receipt();self.assertEqual(r['exit_code'],0)
        self.assertTrue(self.c.verify(self.l,'v',r,artifact_path=self.file));self.assertEqual(self.c.state('task')['status'],'verified')
        self.assertFalse(self.c.verify(self.l,'v2',r,artifact_path=self.file))
        self.c.close();self.c=Controller(self.db,run_id='run',key=self.key,clock=lambda:self.now)
        self.assertEqual(self.c.state('task')['status'],'verified')
        self.assertEqual(self.c.db.execute('SELECT count(*) FROM consumed_receipt').fetchone()[0],1)
    def test_agent_self_claim_rejected(self):
        with self.assertRaises(TransitionError):self.c.append(self.l,'forge','verified',{'artifact_hash':self.digest,'evidence':{'test_success':True}})
        self.assertEqual(self.c.state('task')['status'],'claimed_done')
    def test_wrong_command_and_changed_artifact(self):
        r=self.receipt();payload={k:v for k,v in r.items() if k!='signature'}
        self.assertFalse(self.c.verify(self.l,'bad-command',issue({**payload,'command_hash':'f'*64},key=self.key),artifact_path=self.file))
        self.file.write_bytes(b'AGENTLAB: altered')
        self.assertFalse(self.c.verify(self.l,'changed',self.receipt(),artifact_path=self.file))
        self.assertFalse(self.c.verify(self.l,'old-valid-receipt',r,artifact_path=self.file))
        self.assertEqual(self.c.db.execute('SELECT count(*) FROM consumed_receipt').fetchone()[0],0)
    def test_fenced_old_lease(self):
        r=self.receipt();self.now+=61;new=self.c.claim('task','new')
        with self.assertRaises(TransitionError):self.c.verify(self.l,'stale',r,artifact_path=self.file)
        self.assertTrue(self.c.verify(new,'fresh',r,artifact_path=self.file))
    def test_conflict_rollback_receipt(self):
        r=self.receipt()
        self.assertFalse(self.c.verify(self.l,'q',r,artifact_path=self.file))
        self.assertEqual(self.c.db.execute('SELECT count(*) FROM consumed_receipt').fetchone()[0],0)
        self.assertTrue(self.c.verify(self.l,'v',r,artifact_path=self.file))
if __name__=='__main__':unittest.main()
