import os, unittest
from contextlib import contextmanager
from unittest import mock
import fakeredis
from opspilot import tracing
from opspilot.cache import RedisCache, RedisRateLimiter
from tests.helpers import make_agent

class RedisTest(unittest.TestCase):
    def test_cache_roundtrip_and_ttl(self):
        c = RedisCache(fakeredis.FakeRedis(), ttl=60)
        self.assertIsNone(c.get(("policy", "x")))
        c.set(("policy", "x"), "answer")
        self.assertEqual(c.get(("policy", "x")), "answer")
        self.assertEqual((c.hits, c.misses), (1, 1))
        self.assertGreater(c.r.ttl(c.prefix + repr(("policy", "x"))), 0)

    def test_rate_limit_window(self):
        t = [100.0]
        rl = RedisRateLimiter(fakeredis.FakeRedis(), max_calls=2, window=60, now=lambda: t[0])
        self.assertEqual([rl.allow("ip") for _ in range(3)], [True, True, False])
        self.assertTrue(rl.allow("other"))
        t[0] += 61
        self.assertTrue(rl.allow("ip"))

    def test_agent_uses_redis_cache(self):
        agent, _ = make_agent(cache=RedisCache(fakeredis.FakeRedis()))
        agent.handle("C1", "What is your refund policy?")
        again = agent.handle("C1", "what is your refund policy")
        self.assertIn("cache_hit", [e["step"] for e in again["events"]])

    def test_redis_outage_fails_open(self):
        broken = mock.Mock(); broken.get.side_effect = broken.set.side_effect = broken.pipeline.side_effect = ConnectionError
        self.assertIsNone(RedisCache(broken).get("k"))
        self.assertTrue(RedisRateLimiter(broken).allow("ip"))

class TracingTest(unittest.TestCase):
    def test_noop_without_keys(self):
        with mock.patch.dict(os.environ, {}, clear=True), tracing.trace("chat") as span:
            span.update(output="x")

    def test_spans_recorded_with_keys(self):
        seen = []
        class Span:
            def update(self, **kw): seen.append(("update", kw))
            def start_observation(self, **kw): seen.append(("child", kw["name"])); return self
            def end(self): pass
        class Client:
            @contextmanager
            def start_as_current_observation(self, **kw):
                seen.append(("root", kw["name"])); yield Span()
        with mock.patch.dict(os.environ, {"LANGFUSE_PUBLIC_KEY": "pk"}), mock.patch.object(tracing, "get_client", Client):
            with tracing.trace("chat", input="hi") as span:
                tracing.record_event(span, {"step": "tool", "name": "get_order_status"})
        self.assertEqual(seen, [("root", "chat"), ("child", "get_order_status")])


class LlmFailureTest(unittest.TestCase):
    def test_any_provider_error_falls_back_to_template(self):
        from opspilot.llm import LLMRouter
        def boom(prompt): raise ValueError("404 model not found")
        agent, _ = make_agent(router=LLMRouter([("gemini", boom), ("groq", boom)]))
        st = agent.handle("C1", "refund ORD-1002")
        self.assertEqual(st["outcome"], "pending_approval")
        self.assertIn("llm_unavailable", [e["step"] for e in st["events"]])
