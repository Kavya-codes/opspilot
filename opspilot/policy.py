"""Refund policy as code. The LLM never decides eligibility; this function does."""
from datetime import date
from .config import REFUND_WINDOW_DAYS, REVIEW_GRACE_DAYS

POLICY_DOCS = [
    {"id": "P1", "text": "Refund window: physical items can be refunded within 7 days of delivery."},
    {"id": "P2", "text": "Late requests: refund requests made 8 to 10 days after delivery are reviewed by a human agent; after 10 days they are not eligible."},
    {"id": "P3", "text": "Digital products such as online courses and software licences are non-refundable once delivered."},
    {"id": "P4", "text": "Orders that have not been delivered cannot be refunded, but they can be cancelled instead."},
    {"id": "P5", "text": "Refunds up to Rs 1,000 that meet policy are processed automatically; higher amounts need human approval."},
    {"id": "P6", "text": "Refunds go back to the original payment method within 5 to 7 business days."},
]

def evaluate_refund(order, today: date) -> dict:
    """Returns {decision: eligible|needs_review|ineligible, reason, policy_ids}."""
    def out(decision, reason, ids):
        return {"decision": decision, "reason": reason, "policy_ids": ids}

    status = order["status"]
    if status == "refunded":
        return out("ineligible", "this order has already been refunded", [])
    if status == "cancelled":
        return out("ineligible", "this order was cancelled, so there is nothing to refund", [])
    if status != "delivered":
        return out("ineligible", "it has not been delivered yet (it can be cancelled instead)", ["P4"])
    if order["category"] == "digital":
        return out("ineligible", "digital products are non-refundable once delivered", ["P3"])
    days = (today - date.fromisoformat(order["delivered_on"])).days
    if days <= REFUND_WINDOW_DAYS:
        return out("eligible", f"within the {REFUND_WINDOW_DAYS}-day refund window", ["P1"])
    if days <= REVIEW_GRACE_DAYS:
        return out("needs_review", f"requested {days} days after delivery (window is {REFUND_WINDOW_DAYS}); needs human review", ["P1", "P2"])
    return out("ineligible", f"requested {days} days after delivery and the refund window is {REFUND_WINDOW_DAYS} days", ["P1", "P2"])
