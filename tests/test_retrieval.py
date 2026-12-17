import unittest
from opspilot.policy import POLICY_DOCS
from opspilot.retrieval import HybridRetriever

class FakeEmbedder:
    """"cash" and "original payment method" share a meaning but no words: only the dense side can connect them."""
    def embed(self, texts):
        return [[1.0, 0.0] if ("cash" in t or "original payment method" in t) else [0.0, 1.0] for t in texts]

class Broken:
    def embed(self, texts): raise RuntimeError("quota")

class HybridTest(unittest.TestCase):
    def test_dense_side_adds_a_hit_bm25_misses(self):
        q = "how soon does my cash come home"
        lexical = [d["id"] for d in HybridRetriever(POLICY_DOCS, Broken()).search(q)]
        hybrid = [d["id"] for d in HybridRetriever(POLICY_DOCS, FakeEmbedder()).search(q)]
        self.assertNotIn("P6", lexical)
        self.assertEqual(hybrid[0], "P6")

    def test_embedder_failure_falls_back_to_bm25(self):
        r = HybridRetriever(POLICY_DOCS, Broken())
        self.assertEqual(r.search("refund window days")[0]["id"], "P1")
