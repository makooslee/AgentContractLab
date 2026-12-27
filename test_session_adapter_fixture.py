import tempfile,pathlib,unittest,sqlite3
from session_adapter_fixture import FixtureAdapter,AdapterError

class AdapterFixtureTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=pathlib.Path(self.tmp.name);self.db=self.root/'checkpoint.sqlite'
    def tearDown(self):self.tmp.cleanup()
    def adapter(self,root=None,session='stable-fixture'):
        return FixtureAdapter(root or self.root,session_id=session,dbpath=self.db)
    def test_real_persistent_process_and_conflict(self):
        a=self.adapter()
        try:
            pid=a.proc.pid;r1=a.request('a',{'task':'one'});r2=a.request('b',{'task':'two'})
            self.assertFalse(r1['replayed']);self.assertFalse(r2['replayed']);self.assertEqual(a.proc.pid,pid)
            self.assertTrue(a.request('a',{'task':'one'})['replayed'])
            with self.assertRaises(AdapterError):a.request('a',{'task':'different'})
        finally:a.close()
        with sqlite3.connect(self.db) as d:self.assertEqual(d.execute('SELECT count(*) FROM executed').fetchone()[0],2)
    def test_commit_ack_lost_resume(self):
        a=self.adapter()
        try:
            with self.assertRaises(AdapterError):a.request('a',{'task':'one'},fault_after_commit=True)
        finally:a.close()
        self.assertEqual(a.proc.returncode,88)
        a=self.adapter()
        try:
            r=a.request('a',{'task':'one'})
            self.assertTrue(r['replayed'])
            self.assertEqual(r['session_id'],'stable-fixture')
        finally:a.close()
        with sqlite3.connect(self.db) as d:self.assertEqual(d.execute('SELECT count(*) FROM executed').fetchone()[0],1)
    def test_forged_response_rejected(self):
        from unittest.mock import patch
        a=self.adapter()
        try:
            with patch.object(a,'_response',return_value={'type':'result','session_id':'stable-fixture','request_id':'a','payload_hash':'bad','receipt':'bad','replayed':False}):
                with self.assertRaises(AdapterError):a.request('a',{'task':'one'})
        finally:a.close()
    def test_cwd_and_session_identity_mismatch(self):
        a=self.adapter();a.close()
        other=self.root/'other';other.mkdir()
        with self.assertRaises(AdapterError):self.adapter(other)
        with self.assertRaises(AdapterError):self.adapter(session='other')
if __name__=='__main__':unittest.main()
