"""Portable NDJSON adapter contract tested against a real local subprocess.

No provider credentials, no models, no arbitrary command execution. The
fixture worker itself supplies persisted idempotency; a real provider must
demonstrate equivalent admission/resume guarantees before being enabled.
"""
import json
import hashlib
import os
from pathlib import Path
import selectors
import subprocess
import sys
import time

class AdapterError(RuntimeError):pass

def digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False).encode()).hexdigest()


class FixtureAdapter:
    def __init__(self,workspace,*,session_id,dbpath):
        self.workspace=Path(workspace).resolve(strict=True)
        self.session_id=session_id
        worker=Path(__file__).with_name('fixture_session_worker.py').resolve(strict=True)
        self.buffer=b''
        self.proc=subprocess.Popen([sys.executable,'-I',str(worker),'--session',session_id,'--database',str(Path(dbpath).resolve())],
              cwd=self.workspace,env={'PATH':'/usr/bin:/bin'},stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,bufsize=0)
        try:
            self.init=self._response()
            if self.init!={'type':'init','session_id':session_id,'cwd':str(self.workspace),'provider':'local_fixture','model':None}:raise AdapterError('unknown session/route')
        except BaseException:self.close();raise

    def _response(self,timeout=5):
        end=time.monotonic()+timeout
        with selectors.DefaultSelector() as sel:
            sel.register(self.proc.stdout,selectors.EVENT_READ)
            while b'\n' not in self.buffer:
                wait=end-time.monotonic()
                if wait<=0 or not sel.select(wait):raise AdapterError('bounded response timeout')
                data=os.read(self.proc.stdout.fileno(),4096)
                if not data:raise AdapterError('worker exited before response')
                self.buffer+=data
                if len(self.buffer)>65536:raise AdapterError('oversized response')
        line,self.buffer=self.buffer.split(b'\n',1)
        try:return json.loads(line)
        except ValueError as e:raise AdapterError('invalid worker JSON') from e

    def request(self,request_id,payload,*,fault_after_commit=False):
        if type(request_id) is not str or not request_id or type(payload) is not dict:raise ValueError('request identity required')
        raw=json.dumps({'type':'request','request_id':request_id,'payload':payload,'fault_after_commit':fault_after_commit},sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False).encode()
        if len(raw)>4096:raise ValueError('bounded request')
        try:self.proc.stdin.write(raw+b'\n');self.proc.stdin.flush()
        except OSError as e:raise AdapterError('worker disconnected') from e
        r=self._response()
        if type(r) is not dict:raise AdapterError('invalid response object')
        if r.get('type')=='conflict' and r.get('request_id')==request_id:raise AdapterError('request ID reused with different payload')
        if r.get('type')!='result' or r.get('request_id')!=request_id or r.get('session_id')!=self.session_id:raise AdapterError('unverified response identity')
        h=digest(payload)
        expected=digest({'session':self.session_id,'request':request_id,'payload':h})
        if r.get('payload_hash')!=h or r.get('receipt')!=expected or type(r.get('replayed')) is not bool:
            raise AdapterError('response receipt or payload mismatch')
        return r

    def close(self):
        if self.proc.stdin and not self.proc.stdin.closed:self.proc.stdin.close()
        try:self.proc.wait(timeout=3)
        except subprocess.TimeoutExpired:self.proc.terminate();self.proc.wait(timeout=3)
        finally:
            if self.proc.stdout:self.proc.stdout.close()
