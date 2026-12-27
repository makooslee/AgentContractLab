"""Trusted controller integration candidate, not a general execution sandbox.

Reuse the first local event kernel. Only the trusted controller can hold its
explicit receipt key: agents can propose claimed_done, never append verified.
A fenced task lease, one-time receipt and verified event commit atomically.
"""
from dataclasses import dataclass
from pathlib import Path
import hashlib
import json
import secrets
import sqlite3
import subprocess
import sys
import time

from state_kernel_candidate import Journal, TransitionError, ConflictError, reduce_state
from secure_receipts_candidate import Expected, issue, valid


def _json(obj):
    return json.dumps(obj,sort_keys=True,ensure_ascii=False,separators=(',',':'),allow_nan=False)


def _hash(value):
    return hashlib.sha256(value).hexdigest()


def _identity(value):
    return type(value) is str and 0 < len(value) <= 256


def _sha(value):
    return type(value) is str and len(value)==64 and all(c in '0123456789abcdef' for c in value)


@dataclass(frozen=True)
class Lease:
    task_id:str
    owner:str
    fence:int


class Controller(Journal):
    def __init__(self,path,*,run_id,key,clock=time.time):
        if type(key) is not bytes or len(key)<32 or not _identity(run_id):
            raise ValueError('explicit trusted key and run identity required')
        super().__init__(path)
        self.key,self.run_id,self.clock=key,run_id,clock
        self.db.execute('PRAGMA busy_timeout=5000')
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS task_contract(task_ref TEXT PRIMARY KEY, command_hash TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS task_lease(task_ref TEXT PRIMARY KEY, owner TEXT NOT NULL, fence INTEGER NOT NULL, expiry REAL NOT NULL);
            CREATE TABLE IF NOT EXISTS consumed_receipt(nonce TEXT PRIMARY KEY, task_ref TEXT UNIQUE NOT NULL, evidence_hash TEXT NOT NULL);
            CREATE TRIGGER IF NOT EXISTS no_receipt_update BEFORE UPDATE ON consumed_receipt BEGIN SELECT RAISE(ABORT,'immutable receipt'); END;
            CREATE TRIGGER IF NOT EXISTS no_receipt_delete BEFORE DELETE ON consumed_receipt BEGIN SELECT RAISE(ABORT,'immutable receipt'); END;
        """)

    def _ref(self,task):
        return _json([self.run_id,task])

    def claim(self,task,owner,ttl=60):
        if not _identity(task) or not _identity(owner) or type(ttl) not in (int,float) or not 0<ttl<=3600:raise ValueError('invalid lease')
        ref=self._ref(task)
        self.db.execute('BEGIN IMMEDIATE')
        try:
            r=self.db.execute('SELECT owner,fence,expiry FROM task_lease WHERE task_ref=?',(ref,)).fetchone()
            now=self.clock()
            if r and r[2]>now:raise TransitionError('already leased')
            fence=1 if r is None else r[1]+1
            self.db.execute('INSERT OR REPLACE INTO task_lease VALUES(?,?,?,?)',(ref,owner,fence,now+ttl))
            self.db.execute('COMMIT')
            return Lease(task,owner,fence)
        except BaseException:
            self.db.execute('ROLLBACK');raise

    def _check(self,lease):
        ref=self._ref(lease.task_id)
        r=self.db.execute('SELECT owner,fence,expiry FROM task_lease WHERE task_ref=?',(ref,)).fetchone()
        if not r or r[:2]!=(lease.owner,lease.fence) or r[2]<=self.clock():
            raise TransitionError('fenced or expired lease')
        return ref

    def append(self,lease,event_id,kind,payload):
        if kind=='verified':raise TransitionError('only trusted receipt verification can complete')
        if not event_id or type(payload) is not dict:raise ValueError('invalid event')
        self.db.execute('BEGIN IMMEDIATE')
        try:
            ref=self._check(lease);encoded=_json(payload)
            old=self.db.execute('SELECT task_id,kind,payload FROM events WHERE event_id=?',(event_id,)).fetchone()
            if old:
                if old!=(ref,kind,encoded):raise ConflictError('event id collision')
                self.db.execute('COMMIT');return False
            if kind=='queued':
                if not _sha(payload.get('command_hash')):raise ValueError('trusted command digest required')
                self.db.execute('INSERT INTO task_contract VALUES(?,?)',(ref,payload['command_hash']))
            if kind=='claimed_done' and not _sha(payload.get('artifact_hash')):
                raise ValueError('actual artifact digest required')
            reduce_state(self._state(ref),kind,payload)
            self.db.execute('INSERT INTO events(event_id,task_id,kind,payload) VALUES(?,?,?,?)',(event_id,ref,kind,encoded))
            self.db.execute('COMMIT');return True
        except BaseException:
            self.db.execute('ROLLBACK');raise

    def verify(self,lease,event_id,receipt,*,artifact_path):
        """No public verified transition: authenticate then commit receipt+event."""
        if not event_id:raise ValueError('event id required')
        self.db.execute('BEGIN IMMEDIATE')
        try:
            ref=self._check(lease);state=self._state(ref)
            if state['status']!='claimed_done':
                self.db.execute('ROLLBACK');return False
            command=self.db.execute('SELECT command_hash FROM task_contract WHERE task_ref=?',(ref,)).fetchone()
            if not command:
                self.db.execute('ROLLBACK');return False
            expected=Expected(self.run_id,lease.task_id,command[0],state['artifact_hash'])
            # Recheck controller-owned artifact bytes at the commit boundary.
            # Production must provide an immutable controller snapshot, not an agent-writable path.
            artifact=Path(artifact_path)
            if artifact.is_symlink() or not artifact.is_file() or artifact.stat().st_size>100_000 or _hash(artifact.read_bytes())!=expected.artifact_hash or not valid(receipt,expected,key=self.key):
                self.db.execute('ROLLBACK');return False
            evidence_hash=_hash(_json(receipt).encode())
            payload={'artifact_hash':expected.artifact_hash,'evidence':{'artifact_hash':expected.artifact_hash,'test_success':True,'evidence_id':evidence_hash}}
            reduce_state(state,'verified',payload)
            self.db.execute('INSERT INTO consumed_receipt VALUES(?,?,?)',(receipt['nonce'],ref,evidence_hash))
            self.db.execute('INSERT INTO events(event_id,task_id,kind,payload) VALUES(?,?,?,?)',(event_id,ref,'verified',_json(payload)))
            self.db.execute('COMMIT');return True
        except sqlite3.IntegrityError:
            self.db.execute('ROLLBACK');return False
        except BaseException:
            self.db.execute('ROLLBACK');raise

    def state(self,task):return self._state(self._ref(task))


# Fixed, testable verification command. No shell, no user-supplied code/command.
# The process gets no signing key. This is a controlled fixture runner only.
_FIXTURE_CHECK="import pathlib,sys; sys.exit(0 if pathlib.Path(sys.argv[1]).read_bytes().startswith(b'AGENTLAB:') else 1)"


def fixture_argv(path):
    return [sys.executable,'-I','-c',_FIXTURE_CHECK,str(Path(path).resolve())]


def command_hash(argv):
    """Bind the exact command including its resolved artifact path.

    Seal the artifact first, then build the command contract against the
    immutable snapshot path; a different path intentionally fails verification.
    """
    return _hash(_json(argv).encode())


def run_fixture_check(path,*,run_id,task_id,key):
    path=Path(path)
    if not path.is_file() or path.is_symlink() or path.stat().st_size>100_000:
        raise ValueError('controlled bounded fixture only')
    argv=fixture_argv(path);before=_hash(path.read_bytes())
    try:
        proc=subprocess.run(argv,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                            cwd=path.parent,env={'PATH':'/usr/bin:/bin'},timeout=5,check=False)
        code=proc.returncode
    except subprocess.TimeoutExpired:code=124
    after=_hash(path.read_bytes())
    return issue({'run_id':run_id,'task_id':task_id,'command_hash':command_hash(argv),
                  'artifact_hash_before':before,'artifact_hash_after':after,'exit_code':code,
                  'nonce':secrets.token_hex(16)},key=key)
