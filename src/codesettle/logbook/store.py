import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

from codesettle.contracts import Fault, encode
from codesettle.logbook.schema import SCHEMA, after_prefix, event


class Shelf:
    def __init__(self, path):
        self.memory = str(path) == ":memory:"
        self.anchor = None
        if self.memory:
            self.path = f"file:codesettle-{uuid4().hex}?mode=memory&cache=shared"
            self.anchor = self.connect()
        else:
            self.path = Path(path)
            self.path.parent.mkdir(parents=True, exist_ok=True)
        try:
            with self.connection() as db:
                version = db.execute("PRAGMA user_version").fetchone()[0]
                if version == 0:
                    if not self.memory:
                        db.execute("PRAGMA journal_mode=WAL")
                    db.executescript("BEGIN IMMEDIATE;" + SCHEMA + "COMMIT;")
                elif version != 1:
                    raise Fault("database-format", "Unknown training shelf format")
        except BaseException:
            self.close()
            raise

    def connect(self):
        return sqlite3.connect(self.path, uri=self.memory, isolation_level=None, timeout=5)

    @contextmanager
    def connection(self):
        db = self.connect()
        try:
            yield db
        finally:
            db.close()

    @contextmanager
    def session(self, write):
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            try:
                yield Transaction(db)
                db.commit()
            except BaseException:
                db.rollback()
                raise

    def close(self):
        if self.anchor is not None:
            self.anchor.close()
            self.anchor = None


class Transaction:
    def __init__(self, db):
        self.db = db

    def get(self, shelf, run, loc):
        row = self.db.execute(
            "SELECT doc FROM records WHERE shelf=? AND run=? AND loc=?", (shelf, run, loc)
        ).fetchone()
        return json.loads(row[0]) if row else None

    def need(self, shelf, run, loc, code):
        value = self.get(shelf, run, loc)
        if value is None:
            raise Fault(code, f"No {shelf} record at {run}/{loc}", 404)
        return value

    def put(self, shelf, run, loc, value):
        self.db.execute(
            "INSERT INTO records VALUES (?, ?, ?, ?)", (shelf, run, loc, encode(value))
        )

    def upsert(self, shelf, run, loc, value):
        self.db.execute(
            "INSERT INTO records VALUES (?, ?, ?, ?) "
            "ON CONFLICT(shelf, run, loc) DO UPDATE SET doc=excluded.doc",
            (shelf, run, loc, encode(value)),
        )

    def prefix(self, shelf, run, prefix):
        query = "SELECT doc FROM records WHERE shelf=? AND run=? AND loc>=? AND loc<? ORDER BY loc"
        return [
            json.loads(row[0])
            for row in self.db.execute(query, (shelf, run, prefix, after_prefix(prefix)))
        ]

    def plans(self, after, limit):
        query = "SELECT doc FROM records WHERE shelf='plan' AND run>? ORDER BY run LIMIT ?"
        return [json.loads(row[0]) for row in self.db.execute(query, (after, limit))]

    def record(self, run, kind, detail):
        cursor = self.db.execute(
            "INSERT INTO events(run, kind, block, doc) VALUES (?, ?, ?, ?)",
            (run, kind, detail.get("block"), encode(detail)),
        )
        return cursor.lastrowid

    def history(self, run, after, limit):
        query = (
            "SELECT seq, kind, doc FROM events WHERE run=? AND seq>? ORDER BY seq LIMIT ?"
        )
        return [event(*row) for row in self.db.execute(query, (run, after, limit))]

    def block_history(self, run, block, after, limit):
        query = (
            "SELECT seq, kind, doc FROM events WHERE run=? AND kind='adopted' "
            "AND block=? AND seq>? ORDER BY seq LIMIT ?"
        )
        return [event(*row) for row in self.db.execute(query, (run, block, after, limit))]

    def counts(self, run):
        return dict(
            self.db.execute(
                "SELECT shelf, count(*) FROM records WHERE run=? GROUP BY shelf", (run,)
            )
        )

    def event_counts(self, run):
        query = "SELECT kind, count(*) FROM events WHERE run=? GROUP BY kind"
        return dict(self.db.execute(query, (run,)))
