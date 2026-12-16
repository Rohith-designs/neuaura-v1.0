from sqlalchemy import inspect, text
from sqlalchemy.engine import Connection


_COLUMN_PATCHES: list[tuple[str, str, str]] = [
    ("restaurant_settings", "shared_food_runner_mode", "BOOLEAN NOT NULL DEFAULT 0"),
    ("service_sessions", "consent_updated_at", "DATETIME"),
    ("service_sessions", "closed_by_user_id", "VARCHAR(36)"),
    ("service_sessions", "closure_reason", "VARCHAR(60) NOT NULL DEFAULT ''"),
    ("orders", "payload_hash", "VARCHAR(64)"),
    ("bills", "version", "INTEGER NOT NULL DEFAULT 1"),
    ("bills", "is_stale", "BOOLEAN NOT NULL DEFAULT 0"),
    ("bills", "stale_reason", "TEXT NOT NULL DEFAULT ''"),
    ("bills", "orders_fingerprint", "VARCHAR(64) NOT NULL DEFAULT ''"),
    ("payments", "bill_version", "INTEGER NOT NULL DEFAULT 1"),
    ("payments", "payload_hash", "VARCHAR(64)"),
]


def ensure_v1_1_schema(conn: Connection) -> None:
    """Non-destructively add any missing v1.1 columns to pre-existing databases."""
    inspector = inspect(conn)
    existing_tables = set(inspector.get_table_names())
    cols_cache: dict[str, set[str]] = {}

    for table_name, col_name, col_ddl in _COLUMN_PATCHES:
        if table_name not in existing_tables:
            continue
        if table_name not in cols_cache:
            cols_cache[table_name] = {c["name"] for c in inspector.get_columns(table_name)}
        if col_name not in cols_cache[table_name]:
            if conn.dialect.name == "postgresql":
                pg_ddl = col_ddl.replace("DATETIME", "TIMESTAMP WITH TIME ZONE").replace("DEFAULT 0", "DEFAULT FALSE")
                conn.execute(text(f"ALTER TABLE {table_name} ADD COLUMN {col_name} {pg_ddl}"))
            else:
                conn.execute(text(f"ALTER TABLE {table_name} ADD COLUMN {col_name} {col_ddl}"))
            cols_cache[table_name].add(col_name)
