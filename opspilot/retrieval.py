"""Tiny BM25 over policy snippets. Swap for Postgres full-text + pgvector (hybrid, RRF) in production."""
import math, re
from collections import Counter

def tokenize(text: str):
    return [t[:-1] if len(t) > 3 and t.endswith("s") else t for t in re.findall(r"[a-z0-9]+", text.lower())]

class PolicyRetriever:
    def __init__(self, docs, k1=1.5, b=0.75):
        self.docs, self.k1, self.b = docs, k1, b
        self.toks = [tokenize(d["text"]) for d in docs]
        self.avg = sum(map(len, self.toks)) / len(self.toks)
        self.df = Counter(t for ts in self.toks for t in set(ts))

    def search(self, query: str, k: int = 2):
        q = tokenize(query)
        n = len(self.docs)
        scored = []
        for doc, ts in zip(self.docs, self.toks):
            tf, score = Counter(ts), 0.0
            for t in q:
                if t not in tf:
                    continue
                idf = math.log(1 + (n - self.df[t] + 0.5) / (self.df[t] + 0.5))
                score += idf * tf[t] * (self.k1 + 1) / (tf[t] + self.k1 * (1 - self.b + self.b * len(ts) / self.avg))
            if score > 0:
                scored.append((score, doc))
        return [d for _, d in sorted(scored, key=lambda x: -x[0])[:k]]
