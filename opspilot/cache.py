import re, time
from collections import deque, defaultdict

def normalize(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", "", text.lower())).strip()

class TTLCache:
    """In-memory stand-in for Redis (get/set with TTL). Only cache non-personal answers."""
    def __init__(self, ttl=300, now=time.monotonic):
        self.ttl, self.now, self.data = ttl, now, {}
        self.hits = self.misses = 0
    def get(self, key):
        item = self.data.get(key)
        if item and item[1] > self.now():
            self.hits += 1
            return item[0]
        self.misses += 1
        return None
    def set(self, key, value):
        self.data[key] = (value, self.now() + self.ttl)

class RateLimiter:
    """Sliding window per key (IP). Redis sorted-set version has the same logic."""
    def __init__(self, max_calls=20, window=60, now=time.monotonic):
        self.max, self.window, self.now = max_calls, window, now
        self.calls = defaultdict(deque)
    def allow(self, key) -> bool:
        t, q = self.now(), self.calls[key]
        while q and q[0] <= t - self.window:
            q.popleft()
        if len(q) >= self.max:
            return False
        q.append(t)
        return True
