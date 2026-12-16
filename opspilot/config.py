"""Business rules in one place. Change these, not the code."""
AUTO_REFUND_LIMIT = 1000      # INR: at or below this (and in policy) the agent may refund on its own
REFUND_WINDOW_DAYS = 7        # eligible without review
REVIEW_GRACE_DAYS = 10        # 8-10 days after delivery -> human review; beyond -> ineligible
