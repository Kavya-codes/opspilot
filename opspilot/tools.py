"""Business tools. These are the ONLY code that touches money. Every rule is enforced here,
server-side, so a manipulated prompt cannot talk its way past a limit."""
import sqlite3
from datetime import date
from .config import AUTO_REFUND_LIMIT
from .policy import evaluate_refund

class ToolError(Exception):
    pass

class ToolBox:
    def __init__(self, conn, today: date):
        self.conn, self.today = conn, today

    def _order(self, customer_id, order_id):
        row = self.conn.execute(
            "SELECT * FROM orders WHERE order_id=? AND customer_id=?", (order_id, customer_id)).fetchone()
        if not row:                      # same error for "missing" and "someone else's": no information leak
            raise ToolError("order_not_found")
        return dict(row)

    def get_order_status(self, customer_id, order_id):
        o = self._order(customer_id, order_id)
        return {k: o[k] for k in ("order_id", "item", "amount", "status", "delivered_on")}

    def check_refund_eligibility(self, customer_id, order_id):
        o = self._order(customer_id, order_id)
        return {**evaluate_refund(o, self.today), "amount": o["amount"]}

    def request_approval(self, customer_id, order_id, reason):
        o = self._order(customer_id, order_id)
        if self.conn.execute("SELECT 1 FROM approvals WHERE order_id=? AND status='pending'", (order_id,)).fetchone():
            raise ToolError("already_under_review")
        cur = self.conn.execute(
            "INSERT INTO approvals(order_id, customer_id, amount, reason) VALUES (?,?,?,?)",
            (order_id, customer_id, o["amount"], reason))
        self.conn.commit()
        return {"approval_id": cur.lastrowid, "amount": o["amount"]}

    def decide_approval(self, approval_id, approver, approved: bool):
        """Called only from the admin API (authenticated), never from the agent."""
        cur = self.conn.execute(
            "UPDATE approvals SET status=?, decided_by=? WHERE id=? AND status='pending'",
            ("approved" if approved else "rejected", approver, approval_id))
        self.conn.commit()
        if cur.rowcount == 0:
            raise ToolError("approval_not_pending")

    def issue_refund(self, customer_id, order_id, approval_id=None):
        o = self._order(customer_id, order_id)
        verdict = evaluate_refund(o, self.today)
        if verdict["decision"] == "ineligible":
            raise ToolError("not_eligible: " + verdict["reason"])
        if verdict["decision"] == "needs_review" or o["amount"] > AUTO_REFUND_LIMIT:
            if approval_id is None:
                raise ToolError("approval_required")
            a = self.conn.execute("SELECT * FROM approvals WHERE id=?", (approval_id,)).fetchone()
            if (not a or a["order_id"] != order_id or a["customer_id"] != customer_id
                    or a["status"] != "approved" or a["used"]):
                raise ToolError("invalid_approval")
        try:
            with self.conn:               # one transaction: refund row + order status + approval consumed
                self.conn.execute("INSERT INTO refunds(order_id, amount, approval_id, created_at) VALUES (?,?,?,?)",
                                  (order_id, o["amount"], approval_id, self.today.isoformat()))
                self.conn.execute("UPDATE orders SET status='refunded' WHERE order_id=?", (order_id,))
                if approval_id is not None:
                    self.conn.execute("UPDATE approvals SET used=1 WHERE id=?", (approval_id,))
        except sqlite3.IntegrityError:
            raise ToolError("already_refunded")
        return {"order_id": order_id, "refunded_amount": o["amount"]}   # amount comes from the DB, never from the caller

    def create_support_ticket(self, customer_id, subject, details, order_id=None):
        cur = self.conn.execute(
            "INSERT INTO tickets(customer_id, order_id, subject, details, created_at) VALUES (?,?,?,?,?)",
            (customer_id, order_id, subject, details[:1000], self.today.isoformat()))
        self.conn.commit()
        return {"ticket_id": cur.lastrowid}
