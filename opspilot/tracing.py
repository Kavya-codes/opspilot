"""Langfuse tracing, off unless LANGFUSE_PUBLIC_KEY is set. A tracing failure never breaks a chat request."""
import os
from contextlib import contextmanager
try:
    from langfuse import get_client
except ImportError:
    get_client = None

class _Noop:
    def update(self, **kw): pass
    def end(self): pass
    def start_observation(self, **kw): return _Noop()

@contextmanager
def trace(name, **kw):
    cm = span = None
    if get_client and os.getenv("LANGFUSE_PUBLIC_KEY"):
        try:
            cm = get_client().start_as_current_observation(name=name, as_type="agent", **kw)
            span = cm.__enter__()
        except Exception:
            cm = span = None
    try:
        yield span or _Noop()
    finally:
        if cm:
            try: cm.__exit__(None, None, None)
            except Exception: pass

def record_event(span, ev):
    try:
        span.start_observation(name=ev["step"] if ev["step"] != "tool" else ev["name"],
                               as_type="tool" if ev["step"] == "tool" else "span", metadata=ev).end()
    except Exception:
        pass
