"""UNTESTED in the build sandbox (FastMCP not installable offline). Exposes the business tools over MCP.
Run:  python -m opspilot.mcp_server      (check the FastMCP docs for the current transport options)

SECURITY NOTE: here customer_id is a tool argument for demo simplicity. In a real deployment it must come
from the authenticated session/context, never from model-chosen arguments. issue_refund is safe to expose
because the approval/eligibility rules are enforced inside the tool."""
import os
from datetime import date
from fastmcp import FastMCP
from . import db
from .tools import ToolBox

conn = db.connect(os.getenv("DB_PATH", "opspilot.db")); db.seed(conn)
tools = ToolBox(conn, date.fromisoformat(os.getenv("DEMO_TODAY", "2026-12-12")))
mcp = FastMCP("opspilot-tools")

@mcp.tool
def get_order_status(customer_id: str, order_id: str) -> dict:
    """Look up an order that belongs to this customer."""
    return tools.get_order_status(customer_id, order_id)

@mcp.tool
def check_refund_eligibility(customer_id: str, order_id: str) -> dict:
    """Apply the refund policy to an order. Returns decision: eligible | needs_review | ineligible."""
    return tools.check_refund_eligibility(customer_id, order_id)

@mcp.tool
def issue_refund(customer_id: str, order_id: str, approval_id: int | None = None) -> dict:
    """Refund an order. Amounts above the auto limit or late requests require an approved approval_id."""
    return tools.issue_refund(customer_id, order_id, approval_id)

@mcp.tool
def create_support_ticket(customer_id: str, subject: str, details: str, order_id: str | None = None) -> dict:
    """Open a ticket for a human agent."""
    return tools.create_support_ticket(customer_id, subject, details, order_id)

if __name__ == "__main__":
    mcp.run()
