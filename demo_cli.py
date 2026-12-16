"""Try it locally with zero dependencies:  python demo_cli.py
Customer commands: type a message.  Switch customer: /as C2.  Admin: /pending, /approve <id>, /reject <id>."""
from datetime import date
from opspilot import db
from opspilot.agent import Agent

def main():
    conn = db.fresh()
    agent = Agent(conn, date(2026, 12, 12))
    customer = "C1"
    print("OpsPilot demo. Customers C1-C4 (try: 'refund ORD-1001', 'refund ORD-1002', 'where is ORD-1005'). Ctrl-D to quit.")
    while True:
        try:
            line = input(f"[{customer}] > ").strip()
        except EOFError:
            break
        if not line:
            continue
        if line.startswith("/as "):
            customer = line.split()[1]; continue
        if line == "/pending":
            for r in conn.execute("SELECT id, order_id, amount, reason FROM approvals WHERE status='pending'"):
                print(f"  approval #{r['id']}: {r['order_id']} Rs {r['amount']} ({r['reason']})")
            continue
        if line.startswith(("/approve ", "/reject ")):
            cmd, aid = line.split(); aid = int(aid)
            agent.tools.decide_approval(aid, "admin@demo", cmd == "/approve")
            tid = agent.thread_for_approval(aid)
            if tid:
                for ev, st in agent.resume(tid):
                    print("  ·", ev)
                print("AGENT:", st["reply"])
            continue
        final = None
        for ev, st in agent.stream(customer, line):
            print("  ·", ev); final = st
        print("AGENT:", final["reply"])

if __name__ == "__main__":
    main()
