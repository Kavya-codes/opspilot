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


class RedisCache:
    """Same get/set interface as TTLCache, backed by Redis. Fails open: a Redis outage is a cache miss, not an error."""
    def __init__(self, client, ttl=300, prefix="opspilot:cache:"):
        self.r, self.ttl, self.prefix = client, ttl, prefix
        self.hits = self.misses = 0
    def get(self, key):
        try:
            v = self.r.get(self.prefix + repr(key))
        except Exception:
            v = None
        if v is None:
            self.misses += 1
            return None
        self.hits += 1
        return v.decode() if isinstance(v, bytes) else v
    def set(self, key, value):
        try:
            self.r.set(self.prefix + repr(key), value, ex=self.ttl)
        except Exception:
            pass

class RedisRateLimiter:
    """Sliding window in a Redis sorted set, shared across API instances. Fails open if Redis is down."""
    def __init__(self, client, max_calls=20, window=60, now=time.time, prefix="opspilot:rl:"):
        self.r, self.max, self.window, self.now, self.prefix = client, max_calls, window, now, prefix
    def allow(self, key) -> bool:
        k, t = self.prefix + str(key), self.now()
        try:
            p = self.r.pipeline()
            p.zremrangebyscore(k, 0, t - self.window)
            p.zcard(k)
            _, count = p.execute()
            if count >= self.max:
                return False
            p = self.r.pipeline()
            p.zadd(k, {f"{t}:{id(p)}": t})
            p.expire(k, self.window + 1)
            p.execute()
        except Exception:
            return True
        return True

def make_cache_and_limiter(url=None, max_calls=20, window=60):
    if not url:
        return TTLCache(), RateLimiter(max_calls, window)
    import redis
    client = redis.Redis.from_url(url, socket_timeout=2)
    return RedisCache(client), RedisRateLimiter(client, max_calls, window)
