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


def _cosine(a, b):
    num = sum(x * y for x, y in zip(a, b))
    den = math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b))
    return num / den if den else 0.0

class GeminiEmbedder:
    """Dense embeddings via the Gemini API. Needs GEMINI_API_KEY; not exercised in CI. Check the model name is still served."""
    def __init__(self, api_key, model="gemini-embedding-001"):
        from google import genai
        self.client, self.model = genai.Client(api_key=api_key), model
    def embed(self, texts):
        res = self.client.models.embed_content(model=self.model, contents=texts)
        return [e.values for e in res.embeddings]

class HybridRetriever:
    """BM25 + dense vectors fused with reciprocal rank fusion. If the embedder fails, falls back to BM25 alone."""
    def __init__(self, docs, embedder, rrf_k=60):
        self.docs, self.embedder, self.rrf_k = docs, embedder, rrf_k
        self.bm25 = PolicyRetriever(docs)
        try:
            self.vecs = embedder.embed([d["text"] for d in docs])
        except Exception:
            self.vecs = None
    def search(self, query: str, k: int = 2):
        lexical = self.bm25.search(query, k=len(self.docs))
        if self.vecs is None:
            return lexical[:k]
        try:
            qv = self.embedder.embed([query])[0]
        except Exception:
            return lexical[:k]
        dense = [d for d, _ in sorted(zip(self.docs, self.vecs), key=lambda dv: -_cosine(qv, dv[1]))]
        score = {}
        for ranking in (lexical, dense):
            for rank, d in enumerate(ranking):
                score[d["id"]] = score.get(d["id"], 0) + 1 / (self.rrf_k + rank + 1)
        by_id = {d["id"]: d for d in self.docs}
        return [by_id[i] for i, _ in sorted(score.items(), key=lambda x: -x[1])[:k]]
