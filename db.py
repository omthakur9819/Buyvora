import os
from contextlib import contextmanager

import psycopg2
import psycopg2.extras
from dotenv import load_dotenv

load_dotenv()


def get_conn():
    """
    Connect to PostgreSQL.

    Use EITHER:
      - DATABASE_URL=postgresql://user:pass@host:port/dbname
      - OR separate vars (recommended if your password has @ # % : / etc.):
          PGHOST=127.0.0.1
          PGPORT=5432
          PGUSER=postgres
          PGPASSWORD=your actual password
          PGDATABASE=Buyvora
        Optional: PGSSLMODE=disable   (if SSL errors on localhost)
    """
    dbname = os.environ.get("PGDATABASE", "").strip()
    if "PGPASSWORD" in os.environ and dbname:
        kwargs = {
            "host": os.environ.get("PGHOST", "127.0.0.1"),
            "port": os.environ.get("PGPORT", "5432"),
            "user": os.environ.get("PGUSER", "postgres"),
            "password": os.environ["PGPASSWORD"],
            "dbname": dbname,
        }
        sslmode = os.environ.get("PGSSLMODE", "").strip()
        if sslmode:
            kwargs["sslmode"] = sslmode
        return psycopg2.connect(**kwargs)

    url = os.environ.get("DATABASE_URL", "").strip()
    if url:
        if os.environ.get("PG_APPEND_SSL_DISABLE") == "1" and "sslmode" not in url:
            url = url + ("&" if "?" in url else "?") + "sslmode=disable"
        return psycopg2.connect(url)

    raise RuntimeError(
        "Database not configured. Set DATABASE_URL in .env, "
        "or set PGDATABASE + PGPASSWORD (+ optional PGUSER, PGHOST). "
        "See .env.example."
    )


@contextmanager
def get_cursor(commit=False, dict_rows=False):
    conn = get_conn()
    try:
        cursor_factory = psycopg2.extras.RealDictCursor if dict_rows else None
        cur = conn.cursor(cursor_factory=cursor_factory)
        yield cur
        if commit:
            conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close()
        conn.close()


def init_db():
    """Run schema.sql if present (optional bootstrap)."""
    schema_path = os.path.join(os.path.dirname(__file__), "schema.sql")
    if not os.path.isfile(schema_path):
        return
    with open(schema_path, encoding="utf-8") as f:
        sql = f.read()
    conn = get_conn()
    try:
        conn.autocommit = True
        cur = conn.cursor()
        cur.execute(sql)
        cur.close()
    finally:
        conn.close()
