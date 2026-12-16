import tempfile, unittest
from datetime import date
try:
    import pgserver
except ImportError:
    pgserver = None

@unittest.skipUnless(pgserver, "pgserver not installed")
class PostgresTest(unittest.TestCase):
    def test_pause_survives_restart_then_resumes(self):
        from opspilot import db
        from opspilot.agent import Agent
        from opspilot.store import make_checkpointer
        url = pgserver.get_server(tempfile.mkdtemp()).get_uri()
        today = date(2026, 12, 12)

        def boot():                                   # a "process": fresh connections, fresh Agent
            conn = db.connect(url); db.seed(conn)
            return conn, Agent(conn, today, checkpointer=make_checkpointer(url), mcp=True)

        conn, a1 = boot()
        st = a1.handle("C1", "Refund ORD-1002")
        self.assertEqual(st["status"], "awaiting_approval")
        tid = st["thread_id"]
        a1.tools.decide_approval(st["approval_id"], "admin", True)

        conn2, a2 = boot()                            # restart: nothing in memory
        self.assertEqual(a2.thread_for_approval(st["approval_id"]), tid)
        done = a2.resume_state(tid)
        self.assertEqual(done["outcome"], "refunded", done["facts"])
        self.assertEqual(conn2.execute("SELECT status FROM orders WHERE order_id='ORD-1002'").fetchone()["status"], "refunded")
        self.assertEqual(conn2.execute("SELECT COUNT(*) FROM refunds").fetchone()[0], 1)
