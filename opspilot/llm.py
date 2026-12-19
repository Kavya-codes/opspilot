"""Provider router with failover. The LLM only *phrases* replies; it never chooses actions."""
import re

class RateLimited(Exception):
    """Raise from a provider on HTTP 429."""

class LLMRouter:
    def __init__(self, providers):
        self.providers = providers          # list of (name, callable(prompt)->str)
    def complete(self, prompt: str):
        last = None
        for name, fn in self.providers:
            try:
                return fn(prompt), name
            except Exception as e:           # 429, timeout, bad model name, outage: try the next provider
                last = e
                continue
        raise RuntimeError("all providers unavailable") from last

_AMOUNT = re.compile(r"₹\s?[\d,]+")
_ORDER = re.compile(r"ORD-\d+")

def grounded(candidate: str, reference: str) -> bool:
    """Reject LLM text that introduces amounts or order IDs not present in the verified reply."""
    norm = lambda xs: {x.replace(" ", "").replace(",", "") for x in xs}
    return (norm(_AMOUNT.findall(candidate)) <= norm(_AMOUNT.findall(reference))
            and set(_ORDER.findall(candidate)) <= set(_ORDER.findall(reference)))
