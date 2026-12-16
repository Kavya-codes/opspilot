"""Durable LangGraph checkpoints: Postgres when DATABASE_URL is set, in-memory otherwise (tests/dev)."""
def make_checkpointer(url=None):
    if not url:
        from langgraph.checkpoint.memory import InMemorySaver
        return InMemorySaver()
    import psycopg
    from psycopg.rows import dict_row
    from langgraph.checkpoint.postgres import PostgresSaver
    saver = PostgresSaver(psycopg.connect(url, autocommit=True, row_factory=dict_row, prepare_threshold=0))
    saver.setup()
    return saver
