import os, unittest
os.environ.setdefault("ADMIN_API_KEY", "test-key")
os.environ["DB_PATH"] = ":memory:"
try:
    from fastapi.testclient import TestClient
    from opspilot.api import app
except ImportError:
    app = None

@unittest.skipUnless(app, "fastapi/httpx not installed")
class ApiTest(unittest.TestCase):
    def test_health(self):
        self.assertEqual(TestClient(app).get("/health").json()["status"], "ok")

    def test_pause_approve_resume(self):
        c, me, admin = TestClient(app), {"X-Customer-Id": "C1"}, {"X-Admin-Key": os.environ["ADMIN_API_KEY"]}
        ask = lambda: c.post("/chat", json={"message": "refund ORD-1002"}, headers=me).text
        tid = ask().split('"thread_id": "')[1].split('"')[0]
        self.assertIn("already being reviewed", ask())                    # no duplicate approvals
        pending = c.get("/admin/approvals", headers=admin).json()
        self.assertEqual(len(pending), 1)
        self.assertEqual(c.get(f"/threads/{tid}", headers={"X-Customer-Id": "C2"}).status_code, 404)
        r = c.post(f"/admin/approvals/{pending[0]['id']}/decision", json={"approved": True}, headers=admin)
        self.assertEqual(r.json()["outcome"], "refunded")
        self.assertEqual(c.get(f"/threads/{tid}", headers=me).json()["status"], "done")

    def test_decision_on_orphaned_approval_does_not_500(self):
        from opspilot.api import agent
        c, admin = TestClient(app), {"X-Admin-Key": os.environ["ADMIN_API_KEY"]}
        a = agent.tools.request_approval("C4", "ORD-1009", "test")["approval_id"]     # no thread ever paused for it
        r = c.post(f"/admin/approvals/{a}/decision", json={"approved": False}, headers=admin)
        self.assertEqual(r.status_code, 200)
        self.assertIsNone(r.json()["outcome"])
