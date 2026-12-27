"""Controller-side candidate; independent of either the model or its tool claims.

The trusted runner signs an exact receipt. The controller verifies the
signature and expected binding before committing a single-use nonce and
verified evidence record in the same SQLite transaction. No default key.
"""
from dataclasses import dataclass
import hashlib
import hmac
import json
import sqlite3
import time

FIELDS = frozenset(('run_id', 'task_id', 'command_hash',
                    'artifact_hash_before', 'artifact_hash_after',
                    'exit_code', 'nonce'))


def _hex(value, length):
    return type(value) is str and len(value) == length and all(c in '0123456789abcdef' for c in value)


def _text(value):
    return type(value) is str and 0 < len(value) <= 256


def _canonical(payload):
    if type(payload) is not dict or set(payload) != FIELDS:
        raise ValueError('invalid payload fields')
    if not all(_text(payload[k]) for k in ('run_id', 'task_id')):
        raise ValueError('invalid task identity')
    if not all(_hex(payload[k], 64) for k in ('command_hash','artifact_hash_before','artifact_hash_after')):
        raise ValueError('invalid SHA-256')
    if type(payload['exit_code']) is not int or not _hex(payload['nonce'],32):
        raise ValueError('invalid exit or nonce')
    return json.dumps(payload,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False).encode()


def _key(key):
    if type(key) is not bytes or len(key)<32:
        raise ValueError('supply independent runner key (at least 32 bytes)')


def issue(payload, *, key):
    """Trusted runner utility, never supplied to untrusted agent process."""
    _key(key)
    return {**payload,'signature':hmac.new(key,_canonical(payload),hashlib.sha256).hexdigest()}


@dataclass(frozen=True)
class Expected:
    run_id: str
    task_id: str
    command_hash: str
    artifact_hash: str


def valid(receipt, expected, *, key):
    _key(key)
    try:
        if type(receipt) is not dict or set(receipt)!=FIELDS|{'signature'}:
            return False
        if not _hex(receipt['signature'],64):
            return False
        payload={k:receipt[k] for k in FIELDS}
        sig=hmac.new(key,_canonical(payload),hashlib.sha256).hexdigest()
        return (hmac.compare_digest(sig,receipt['signature']) and
                payload['run_id']==expected.run_id and payload['task_id']==expected.task_id and
                payload['command_hash']==expected.command_hash and
                payload['artifact_hash_before']==payload['artifact_hash_after']==expected.artifact_hash and
                payload['exit_code']==0)
    except (ValueError,TypeError,AttributeError):
        return False


class ReceiptLedger:
    def __init__(self, path, *, key):
        _key(key)
        self.key=key
        self.db=sqlite3.connect(path,isolation_level=None,timeout=5)
        self.db.execute('PRAGMA busy_timeout=5000')
        # Concurrent first-open can report SQLITE_BUSY while switching journal mode.
        deadline=time.monotonic()+5
        while True:
            try:
                self.db.execute('PRAGMA journal_mode=WAL')
                break
            except sqlite3.OperationalError as exc:
                if 'locked' not in str(exc).lower() or time.monotonic()>=deadline:
                    self.db.close()
                    raise
                time.sleep(.02)
        self.db.execute('PRAGMA synchronous=FULL')
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS verified_receipt(
                nonce TEXT PRIMARY KEY, run_id TEXT NOT NULL, task_id TEXT NOT NULL,
                command_hash TEXT NOT NULL, artifact_hash TEXT NOT NULL, receipt_sha256 TEXT NOT NULL,
                UNIQUE(run_id,task_id,command_hash,artifact_hash)
            );
            CREATE TRIGGER IF NOT EXISTS receipts_no_update BEFORE UPDATE ON verified_receipt
            BEGIN SELECT RAISE(ABORT,'immutable receipt'); END;
            CREATE TRIGGER IF NOT EXISTS receipts_no_delete BEFORE DELETE ON verified_receipt
            BEGIN SELECT RAISE(ABORT,'immutable receipt'); END;
        """)

    def consume(self, receipt, expected):
        if not valid(receipt,expected,key=self.key):
            return False
        payload={k:receipt[k] for k in FIELDS}
        digest=hashlib.sha256(_canonical(payload)+receipt['signature'].encode()).hexdigest()
        self.db.execute('BEGIN IMMEDIATE')
        try:
            self.db.execute('INSERT INTO verified_receipt VALUES(?,?,?,?,?,?)',
                (receipt['nonce'],expected.run_id,expected.task_id,expected.command_hash,expected.artifact_hash,digest))
            self.db.execute('COMMIT')
            return True
        except sqlite3.IntegrityError:
            self.db.execute('ROLLBACK')
            return False
        except BaseException:
            self.db.execute('ROLLBACK')
            raise

    def close(self):
        self.db.close()
