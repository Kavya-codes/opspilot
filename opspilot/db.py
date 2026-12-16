"""SQLite for local dev/tests. Schema is plain SQL so porting to Postgres is mechanical
(INTEGER PRIMARY KEY AUTOINCREMENT -> SERIAL, TEXT dates -> DATE/TIMESTAMPTZ)."""
import sqlite3
from datetime import date

SCHEMA = """
CREATE TABLE IF NOT EXISTS orders(
  order_id TEXT PRIMARY KEY, customer_id TEXT NOT NULL, item TEXT NOT NULL,
  category TEXT NOT NULL, amount INTEGER NOT NULL, status TEXT NOT NULL, delivered_on TEXT);
CREATE TABLE IF NOT EXISTS refunds(
  id INTEGER PRIMARY KEY AUTOINCREMENT, order_id TEXT UNIQUE NOT NULL,
  amount INTEGER NOT NULL, approval_id INTEGER, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS approvals(
  id INTEGER PRIMARY KEY AUTOINCREMENT, order_id TEXT NOT NULL, customer_id TEXT NOT NULL,
  amount INTEGER NOT NULL, reason TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'pending',
  decided_by TEXT, used INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS tickets(
  id INTEGER PRIMARY KEY AUTOINCREMENT, customer_id TEXT NOT NULL, order_id TEXT,
  subject TEXT NOT NULL, details TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS threads(thread_id TEXT PRIMARY KEY, state TEXT NOT NULL);
"""

# (order_id, customer, item, category, amount, status, delivered_on)  -- "today" in demos/tests is 2026-12-12
SEED_ORDERS = [
    ("ORD-1001", "C1", "Wireless Earbuds", "physical", 799, "delivered", "2026-12-08"),
    ("ORD-1002", "C1", "Gaming Laptop", "physical", 54999, "delivered", "2026-12-09"),
    ("ORD-1003", "C2", "Online Course", "digital", 1499, "delivered", "2026-12-09"),
    ("ORD-1004", "C2", "Running Shoes", "physical", 2499, "delivered", "2026-11-20"),
    ("ORD-1005", "C3", "Phone Case", "physical", 299, "shipped", None),
    ("ORD-1006", "C3", "Backpack", "physical", 899, "delivered", "2026-12-02"),
    ("ORD-1007", "C1", "Water Bottle", "physical", 450, "delivered", "2026-12-05"),
    ("ORD-1008", "C4", "Headphones", "physical", 1000, "delivered", "2026-12-10"),
    ("ORD-1009", "C4", "Smart Watch", "physical", 1001, "delivered", "2026-12-10"),
    ("ORD-1010", "C2", "Desk Lamp", "physical", 650, "refunded", "2026-12-01"),
    ("ORD-1011", "C1", "Yoga Mat", "physical", 700, "cancelled", None),
]

def connect(path=":memory:"):
    conn = sqlite3.connect(path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    return conn

def seed(conn):
    conn.executemany("INSERT OR IGNORE INTO orders VALUES (?,?,?,?,?,?,?)", SEED_ORDERS)
    conn.commit()

def fresh(today: date | None = None):
    conn = connect()
    seed(conn)
    return conn
