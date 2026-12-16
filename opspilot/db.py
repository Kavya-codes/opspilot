"""SQLite for local dev/tests, Postgres when DATABASE_URL is set (same SQL through a thin adapter)."""
import re, sqlite3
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
  decided_by TEXT, used INTEGER NOT NULL DEFAULT 0, thread_id TEXT);
CREATE TABLE IF NOT EXISTS tickets(
  id INTEGER PRIMARY KEY AUTOINCREMENT, customer_id TEXT NOT NULL, order_id TEXT,
  subject TEXT NOT NULL, details TEXT NOT NULL, created_at TEXT NOT NULL);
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

class Row(tuple):
    """Postgres row that supports both row[0] and row["col"], like sqlite3.Row."""
    def __new__(cls, vals, cols):
        r = super().__new__(cls, vals); r._cols = cols; return r
    def __getitem__(self, k):
        return super().__getitem__(self._cols.index(k) if isinstance(k, str) else k)
    def keys(self): return list(self._cols)

def _row_factory(cur):
    cols = [d.name for d in cur.description or []]
    return lambda vals: Row(vals, cols)

class _Cur:
    def __init__(self, cur, last=None): self.cur, self.lastrowid, self.rowcount = cur, last, cur.rowcount
    def fetchone(self): return self.cur.fetchone()
    def fetchall(self): return self.cur.fetchall()
    def __iter__(self): return iter(self.cur)

class PgConn:
    def __init__(self, url):
        import psycopg
        self.c = psycopg.connect(url, row_factory=_row_factory)
        for stmt in SCHEMA.replace("INTEGER PRIMARY KEY AUTOINCREMENT", "SERIAL PRIMARY KEY").split(";"):
            if stmt.strip(): self.c.execute(stmt)
        self.c.commit()

    @staticmethod
    def _sql(sql):
        sql = sql.replace("?", "%s")
        if sql.lstrip().upper().startswith("INSERT OR IGNORE"):
            sql = sql.replace("INSERT OR IGNORE", "INSERT", 1) + " ON CONFLICT DO NOTHING"
        return sql

    def execute(self, sql, params=()):
        import psycopg
        sql = self._sql(sql)
        returning = re.match(r"\s*INSERT INTO (approvals|tickets|refunds)\b", sql)
        if returning: sql += " RETURNING id"
        try:
            cur = self.c.execute(sql, params)
        except psycopg.errors.UniqueViolation as e:
            self.c.rollback(); raise sqlite3.IntegrityError(str(e))      # same error the tools already handle
        return _Cur(cur, cur.fetchone()[0] if returning else None)

    def executemany(self, sql, rows):
        with self.c.cursor() as cur: cur.executemany(self._sql(sql), rows)
    def __enter__(self): return self
    def __exit__(self, et, ev, tb):
        self.c.rollback() if et else self.c.commit()      # same semantics as `with sqlite_conn:`
    def commit(self): self.c.commit()
    def rollback(self): self.c.rollback()

def connect(path=":memory:"):
    if path.startswith(("postgres://", "postgresql://")):
        return PgConn(path)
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
