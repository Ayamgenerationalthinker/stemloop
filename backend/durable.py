"""Account storage that never forgets.

A Modal Dict is fast and shared by every container, but an entry that nobody reads or
writes for 7 days is deleted. Accounts, payments and sessions can't live with that, so
every one of them is also written as a small JSON file on the Volume (which keeps files
until we delete them). The Dict stays the fast copy; the files are the real record. If the
Dict has lost an entry, it is read back from the file and put in the Dict again.
"""
import hashlib
import json
import os
import threading
import time
from pathlib import Path

PERSIST = ("user:", "uid:", "pay:", "tok:", "revenue:", "msg:")


class DurableStore:
    def __init__(self, cache, root, commit=lambda: None, reload=lambda: None):
        self.cache = cache
        self.root = Path(root)
        self.commit = commit
        self.reload = reload
        self._last_reload = 0.0
        self._lock = threading.Lock()

    # ---------------------------------------------------------------- files
    def _path(self, key):
        h = hashlib.sha256(key.encode()).hexdigest()
        return self.root / h[:2] / f"{h}.json"

    def _read(self, key):
        p = self._path(key)
        if not p.is_file():
            with self._lock:                                 # look for writes from other containers
                if time.time() - self._last_reload > 1.0:
                    self._last_reload = time.time()
                    try:
                        self.reload()
                    except Exception:
                        pass
        try:
            return json.loads(p.read_text())["v"]
        except (FileNotFoundError, ValueError, KeyError):
            return None

    def _write(self, key, value):
        p = self._path(key)
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(f".{os.getpid()}.{threading.get_ident()}.tmp")
        tmp.write_text(json.dumps({"k": key, "v": value, "t": time.time()}))
        os.replace(tmp, p)
        self.commit()

    # ---------------------------------------------------------------- dict interface
    def get(self, key, default=None):
        v = self.cache.get(key)
        if v is None and key.startswith(PERSIST):
            v = self._read(key)
            if v is not None:
                self.cache[key] = v
        return default if v is None else v

    def __getitem__(self, key):
        v = self.get(key)
        if v is None:
            raise KeyError(key)
        return v

    def __contains__(self, key):
        return self.get(key) is not None

    def __setitem__(self, key, value):
        self.cache[key] = value
        if key.startswith(PERSIST):
            self._write(key, value)

    def __delitem__(self, key):
        try:
            del self.cache[key]
        except KeyError:
            pass
        if key.startswith(PERSIST):
            try:
                self._path(key).unlink()
                self.commit()
            except FileNotFoundError:
                pass

    def claim(self, key, ttl=15.0):
        """A short lock shared by every container: True if we got it."""
        now = time.time()
        put = getattr(self.cache, "put", None)
        if put is not None and not isinstance(self.cache, dict):
            if put(key, now, skip_if_exists=True):
                return True
        elif key not in self.cache:
            self.cache[key] = now
            return True
        held = self.cache.get(key)
        if held is not None and now - float(held) > ttl:      # a lock left behind by a crash
            try:
                del self.cache[key]
            except KeyError:
                pass
            return self.claim(key, ttl) if ttl > 0 else False
        return False

    def release(self, key):
        try:
            del self.cache[key]
        except KeyError:
            pass


def backup(root, dest, keep=30):
    """A dated copy of every account, payment and session file (run daily). Protects against a bad
    write or a bug wiping records: any day of the last `keep` can be put back. Returns the file made."""
    import tarfile
    root, dest = Path(root), Path(dest)
    if not root.is_dir():
        return None
    dest.mkdir(parents=True, exist_ok=True)
    out = dest / f"accounts-{time.strftime('%Y-%m-%d', time.gmtime())}.tar.gz"
    tmp = out.with_suffix(".tmp")
    with tarfile.open(tmp, "w:gz") as t:
        t.add(root, arcname="accounts")
    os.replace(tmp, out)
    for old in sorted(dest.glob("accounts-*.tar.gz"))[:-keep]:
        old.unlink(missing_ok=True)
    return out
