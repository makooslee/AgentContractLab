"""Controller-only content-addressed snapshots, no model or external access.

The directory is held by fd, all entries are digest-named, reads use O_NOFOLLOW,
and publishing never replaces an existing digest. An OS boundary must isolate
this controller directory from agent processes; same-UID chmod is not isolation.
"""
from pathlib import Path
import hashlib
import os
import secrets
import stat

MAX_BYTES=100_000

def _stable_read(fd, *, check_ctime=True):
    before=os.fstat(fd)
    if not stat.S_ISREG(before.st_mode) or before.st_size>MAX_BYTES:
        raise ValueError('bounded regular file required')
    chunks=[];remaining=MAX_BYTES+1
    while remaining:
        b=os.read(fd,min(remaining,65536))
        if not b:break
        chunks.append(b);remaining-=len(b)
    after=os.fstat(fd)
    identity=lambda x:(x.st_dev,x.st_ino,x.st_size,x.st_mtime_ns,stat.S_IMODE(x.st_mode),x.st_uid)+( (x.st_ctime_ns,) if check_ctime else () )
    data=b''.join(chunks)
    if len(data)>MAX_BYTES or len(data)!=before.st_size or identity(before)!=identity(after):
        raise ValueError('artifact changed while sealing')
    return data

class SnapshotStore:
    def __init__(self,root):
        self.root=Path(root).absolute()
        self.root.mkdir(mode=0o700,exist_ok=True)
        self.fd=os.open(self.root,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
        s=os.fstat(self.fd)
        if s.st_uid!=os.getuid() or stat.S_IMODE(s.st_mode)!=0o700:
            self.close();raise ValueError('controller directory must be owner-only')
    def close(self):
        os.close(self.fd)
    def read(self,digest):
        if type(digest) is not str or len(digest)!=64 or any(c not in '0123456789abcdef' for c in digest):
            raise ValueError('invalid digest')
        fd=os.open(digest,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK,dir_fd=self.fd)
        try:
            s=os.fstat(fd)
            if s.st_uid!=os.getuid() or stat.S_IMODE(s.st_mode)!=0o400:
                raise ValueError('snapshot permission changed')
            # A concurrent publisher can unlink its temporary hard-link, changing
            # ctime/link count without altering bytes. Digest and fd identity,
            # size, mtime, owner and mode still independently guard snapshots.
            raw=_stable_read(fd,check_ctime=False)
            if hashlib.sha256(raw).hexdigest()!=digest:raise ValueError('snapshot digest mismatch')
            return raw
        finally:os.close(fd)
    def seal(self,source):
        fd=os.open(source,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
        try:raw=_stable_read(fd)
        finally:os.close(fd)
        digest=hashlib.sha256(raw).hexdigest()
        name='.stage-'+secrets.token_hex(16)
        fd=os.open(name,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600,dir_fd=self.fd)
        try:
            with os.fdopen(fd,'wb') as f:
                f.write(raw);f.flush();os.fsync(f.fileno());os.fchmod(f.fileno(),0o400)
            try:os.link(name,digest,src_dir_fd=self.fd,dst_dir_fd=self.fd,follow_symlinks=False)
            except FileExistsError:pass
            if self.read(digest)!=raw:raise ValueError('existing snapshot content mismatch')
        finally:os.unlink(name,dir_fd=self.fd)
        return digest
    def path_for(self,digest):
        self.read(digest)
        # Ensure the named directory still refers to our anchored directory.
        a=os.stat(self.root,follow_symlinks=False);b=os.fstat(self.fd)
        if (a.st_dev,a.st_ino)!=(b.st_dev,b.st_ino):
            raise ValueError('controller directory replaced')
        return self.root/digest
