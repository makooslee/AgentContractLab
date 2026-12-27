"""Local deterministic subprocess fixture; not an AI provider."""
import argparse
import hashlib
import json
import os
import sqlite3
import sys

def canonical(v):return json.dumps(v,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False)
def digest(v):return hashlib.sha256(canonical(v).encode()).hexdigest()
def emit(v):print(canonical(v),flush=True)

p=argparse.ArgumentParser();p.add_argument('--session',required=True);p.add_argument('--database',required=True)
a=p.parse_args()
db=sqlite3.connect(a.database,isolation_level=None,timeout=5)
db.execute('PRAGMA journal_mode=WAL')
db.execute('PRAGMA synchronous=FULL')
db.executescript("""
CREATE TABLE IF NOT EXISTS identity(session TEXT PRIMARY KEY,cwd TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS executed(seq INTEGER PRIMARY KEY,request_id TEXT UNIQUE NOT NULL,payload_hash TEXT NOT NULL,result TEXT NOT NULL);
""")
r=db.execute('SELECT session,cwd FROM identity').fetchone()
if r is None:db.execute('INSERT INTO identity VALUES (?,?)',(a.session,os.getcwd()))
elif r!=(a.session,os.getcwd()):raise SystemExit('session or directory mismatch')
emit({'type':'init','session_id':a.session,'cwd':os.getcwd(),'provider':'local_fixture','model':None})
for line in sys.stdin:
    try:
        e=json.loads(line)
        if set(e)!={'type','request_id','payload','fault_after_commit'} or e['type']!='request' or type(e['request_id']) is not str or not e['request_id'] or type(e['payload']) is not dict or type(e['fault_after_commit']) is not bool:
            raise ValueError('invalid input')
        h=digest(e['payload'])
        db.execute('BEGIN IMMEDIATE')
        old=db.execute('SELECT payload_hash,result FROM executed WHERE request_id=?',(e['request_id'],)).fetchone()
        if old:
            db.execute('COMMIT')
            if old[0]!=h:emit({'type':'conflict','request_id':e['request_id']})
            else:emit({**json.loads(old[1]),'replayed':True})
            continue
        result={'type':'result','session_id':a.session,'request_id':e['request_id'],'payload_hash':h,'receipt':digest({'session':a.session,'request':e['request_id'],'payload':h})}
        db.execute('INSERT INTO executed(request_id,payload_hash,result) VALUES(?,?,?)',(e['request_id'],h,canonical(result)))
        db.execute('COMMIT')
        if e['fault_after_commit']:os._exit(88)
        emit({**result,'replayed':False})
    except (TypeError,ValueError,KeyError):
        if db.in_transaction:db.execute('ROLLBACK')
        emit({'type':'invalid'})
db.close()
