import tempfile, pathlib, unittest, concurrent.futures, secrets
from secure_receipts_candidate import Expected,ReceiptLedger,issue,valid

class ReceiptTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.path=pathlib.Path(self.tmp.name)/'test.sqlite'
        self.key=secrets.token_bytes(32)
        self.expected=Expected('fixture-run','fixture-task','a'*64,'b'*64)
        self.payload={'run_id':self.expected.run_id,'task_id':self.expected.task_id,
                      'command_hash':'a'*64,'artifact_hash_before':'b'*64,
                      'artifact_hash_after':'b'*64,'exit_code':0,'nonce':secrets.token_hex(16)}
    def tearDown(self):self.tmp.cleanup()
    def receipt(self,**changes):return issue({**self.payload,**changes},key=self.key)
    def new(self):return ReceiptLedger(self.path,key=self.key)
    def test_replay_and_reopen(self):
        r=self.receipt();l=self.new()
        self.assertTrue(l.consume(r,self.expected));self.assertFalse(l.consume(r,self.expected));l.close()
        l=self.new();self.assertFalse(l.consume(r,self.expected))
        self.assertFalse(l.consume(self.receipt(nonce=secrets.token_hex(16)),self.expected));l.close()
    def test_concurrent_single_accept(self):
        r=self.receipt()
        def submit(_):
            l=self.new()
            try:return l.consume(r,self.expected)
            finally:l.close()
        with concurrent.futures.ThreadPoolExecutor(8) as pool:
            accepted=list(pool.map(submit,range(16)))
        self.assertEqual(sum(accepted),1)
    def test_wrong_key_tamper_extra(self):
        r=self.receipt()
        self.assertFalse(valid(r,self.expected,key=secrets.token_bytes(32)))
        self.assertFalse(valid({**r,'nonce':secrets.token_hex(16)},self.expected,key=self.key))
        self.assertFalse(valid({**r,'extra':'unexpected'},self.expected,key=self.key))
    def test_failed_or_mutated_not_spent(self):
        l=self.new()
        self.assertFalse(l.consume(self.receipt(exit_code=1),self.expected))
        self.assertFalse(l.consume(self.receipt(artifact_hash_after='c'*64),self.expected))
        self.assertTrue(l.consume(self.receipt(),self.expected));l.close()
    def test_explicit_key_and_invalid_types(self):
        with self.assertRaises(TypeError):issue(self.payload)
        with self.assertRaises(ValueError):issue(self.payload,key=b'short')
        with self.assertRaises(ValueError):self.receipt(exit_code=False)
        with self.assertRaises(ValueError):self.receipt(command_hash='bad')
if __name__=='__main__':unittest.main()
