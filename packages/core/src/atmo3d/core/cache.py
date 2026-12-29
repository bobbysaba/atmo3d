"""The memory budget of 3D volumes that the open runs share."""

import threading
from collections import OrderedDict

class VolumeCache:
    """LRU of full 3D volumes shared by all open runs, within one memory budget.
    Keys are (run path, name, time index)."""

    def __init__(self, cache_gb):
        self.bytes = int(cache_gb * 1024**3)
        self._d = OrderedDict()
        self.lock = threading.Lock()

    def get(self, key):
        with self.lock:
            v = self._d.get(key)
            if v is not None:
                self._d.move_to_end(key)
            return v

    def put(self, key, vol, protect=()):
        """Insert, then evict least-recently-used entries over the budget, never the
        new one nor those in `protect` (the rest of the same request)."""
        with self.lock:
            self._d[key] = vol
            self._d.move_to_end(key)
            total = sum(a.nbytes for a in self._d.values())
            for k in list(self._d):
                if total <= self.bytes:
                    break
                if k != key and k not in protect:
                    total -= self._d.pop(k).nbytes

    def drop(self, pred):
        """Remove entries whose key satisfies pred(key); returns the bytes freed."""
        with self.lock:
            ks = [k for k in self._d if pred(k)]
            return sum(self._d.pop(k).nbytes for k in ks)

    def trim(self, nbytes):
        """Evict least-recently-used entries until `nbytes` are freed."""
        freed = 0
        with self.lock:
            while self._d and freed < nbytes:
                freed += self._d.popitem(last=False)[1].nbytes
        return freed

    def info(self):
        with self.lock:
            return sum(a.nbytes for a in self._d.values()), len(self._d)

    def scoped(self):
        """A view of this cache with keys of its own: runs opened through different
        views never see each other's volumes, but share this one budget."""
        return _Scope(self)


class _Scope:
    """VolumeCache.scoped(): the same calls, keys tagged with this view."""

    def __init__(self, shared):
        self.shared, self.tag = shared, object()

    @property
    def bytes(self):
        return self.shared.bytes

    def get(self, key):
        return self.shared.get((self.tag, key))

    def put(self, key, vol, protect=()):
        self.shared.put((self.tag, key), vol, {(self.tag, k) for k in protect})

    def drop(self, pred):
        return self.shared.drop(lambda k: k[0] is self.tag and pred(k[1]))

    def trim(self, nbytes):
        return self.shared.trim(nbytes)

    def info(self):
        return self.shared.info()
