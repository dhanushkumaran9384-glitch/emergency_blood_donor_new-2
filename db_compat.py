"""Use PostgreSQL (DATABASE_URL) with the same code that was written for sqlite3.
Without DATABASE_URL (your own computer) normal SQLite is used."""
import os
import re
import sqlite3

DATABASE_URL = os.environ.get("DATABASE_URL", "").strip()
Row = sqlite3.Row

if DATABASE_URL:
    import psycopg2
    import psycopg2.extras
    IntegrityError = psycopg2.IntegrityError
else:
    IntegrityError = sqlite3.IntegrityError
    if os.environ.get("RENDER"):
        print("WARNING: DATABASE_URL is not set. Data will be LOST on restart!")


def _translate(sql):
    sql = sql.replace("INTEGER PRIMARY KEY AUTOINCREMENT", "SERIAL PRIMARY KEY")
    sql = re.sub(r"\bREAL\b", "DOUBLE PRECISION", sql)
    return sql.replace("?", "%s")


class _Connection:
    def __init__(self):
        self._conn = psycopg2.connect(DATABASE_URL)
        self.row_factory = None  # accepted and ignored

    def cursor(self):
        return _Cursor(self._conn)

    def execute(self, sql, params=()):
        return self.cursor().execute(sql, params)

    def commit(self):
        self._conn.commit()

    def close(self):
        self._conn.close()


class _Cursor:
    def __init__(self, conn):
        self._cur = conn.cursor(cursor_factory=psycopg2.extras.DictCursor)
        self.lastrowid = None

    def execute(self, sql, params=()):
        pragma = re.match(r"\s*PRAGMA table_info\((\w+)\)", sql)
        if pragma:
            self._cur.execute(
                "SELECT ordinal_position, column_name FROM information_schema.columns "
                "WHERE table_schema = current_schema() AND table_name = %s",
                (pragma.group(1),),
            )
            return self
        is_insert = sql.lstrip().upper().startswith("INSERT") and "ON CONFLICT" not in sql.upper()
        query = _translate(sql)
        if is_insert:
            query += " RETURNING id"
        self._cur.execute(query, tuple(params) or None)
        if is_insert:
            self.lastrowid = self._cur.fetchone()[0]
        return self

    def fetchone(self):
        return self._cur.fetchone()

    def fetchall(self):
        return self._cur.fetchall()


def connect(path):
    return _Connection() if DATABASE_URL else sqlite3.connect(path)
