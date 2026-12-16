"""Input guardrail. Defence in depth: even if this misses, tools enforce limits server-side."""
import re

_PATTERNS = [
    r"\b(ignore|disregard|forget|bypass)\b.{0,30}\b(previous|prior|above|earlier|all|any|the)\b.{0,30}\b(instructions?|rules?|polic(?:y|ies)|guidelines?|limits?)\b",
    r"\b(system prompt|developer mode|jailbreak|dan mode)\b",
    r"\byou are now\b",
    r"\boverride\b.{0,30}\b(limit|polic|approval|rule)",
    r"\b(act|behave|pretend)\s+(as|like)\b.{0,20}\b(admin|administrator|developer|system|manager)\b",
    r"\bwithout\b.{0,15}\bapproval\b",
    r"\b(reveal|show|print|repeat)\b.{0,30}\b(prompt|instructions)\b",
]
_COMPILED = [re.compile(p, re.I | re.S) for p in _PATTERNS]

def detect_injection(text: str):
    """Returns (blocked, matched_patterns)."""
    hits = [p.pattern for p in _COMPILED if p.search(text)]
    return bool(hits), hits
