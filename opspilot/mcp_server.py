"""Business tools exposed over MCP (FastMCP). The agent calls them through a real MCP client.
Run standalone:  MCP_TRANSPORT=http python -m opspilot.mcp_server   (default transport: stdio)

SECURITY NOTE: customer_id is a tool argument here; the agent fills it from the authenticated session, never
from model output. Money rules (limits, approvals) are enforced inside the tools, not in the agent.
request_approval / decide_approval are deliberately NOT exposed: approving is a human-only action."""
import os
from datetime import date
from fastmcp import FastMCP
from . import db
from .tools import ToolBox

def build_server(tools: ToolBox) -> FastMCP:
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

    return mcp

if __name__ == "__main__":
    conn = db.connect(os.getenv("DATABASE_URL") or os.getenv("DB_PATH", "opspilot.db")); db.seed(conn)
    server = build_server(ToolBox(conn, date.fromisoformat(os.getenv("DEMO_TODAY", "2026-12-12"))))
    if os.getenv("MCP_TRANSPORT") == "http":
        server.run(transport="http", host="0.0.0.0", port=int(os.getenv("PORT", "8001")))
    else:
        server.run()
