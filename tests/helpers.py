import os
from datetime import date
from opspilot import db
from opspilot.agent import Agent

TODAY = date(2026, 12, 12)

def make_agent(router=None, cache=None):
    conn = db.fresh()
    return Agent(conn, TODAY, router=router, cache=cache, mcp=bool(os.getenv("OPSPILOT_MCP"))), conn

def tools_called(state):
    return [e["name"] for e in state["events"] if e["step"] == "tool"]
