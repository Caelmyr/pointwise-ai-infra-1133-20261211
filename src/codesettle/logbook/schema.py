import re

from codesettle.contracts import require

STAMP = re.compile("[0-9a-f]{64}")

SCHEMA = """
CREATE TABLE IF NOT EXISTS records (
    shelf TEXT NOT NULL,
    run TEXT NOT NULL,
    loc TEXT NOT NULL,
    doc TEXT NOT NULL,
    PRIMARY KEY (shelf, run, loc)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS events (
    seq INTEGER PRIMARY KEY,
    run TEXT NOT NULL,
    kind TEXT NOT NULL,
    block TEXT,
    doc TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS events_run ON events (run, seq);
CREATE INDEX IF NOT EXISTS events_block ON events (run, kind, block, seq);
PRAGMA user_version=1;
"""


def fingerprint(value):
    require(
        isinstance(value, str) and STAMP.fullmatch(value),
        "stamp",
        "Expected a 64 character hexadecimal fingerprint",
    )
    return value


def event(seq, kind, document):
    import json

    return {"seq": seq, "kind": kind, "detail": json.loads(document)}


def after_prefix(prefix):
    # Identifiers are ASCII and never include a tilde.
    return prefix + "~"
