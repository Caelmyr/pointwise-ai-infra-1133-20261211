from codesettle.contracts import fields, integer, key
from codesettle.layout.service import config


def timeline(tx, body):
    fields(body, "run after limit")
    run = config(tx, body["run"])["run"]
    after = integer(body["after"], "cursor", 2**63 - 1)
    limit = integer(body["limit"], "limit", 100, 1)
    events = tx.history(run, after, limit)
    return {"run": run, "events": events, "after": events[-1]["seq"] if events else after}


def inventory(tx, body):
    fields(body, "run")
    run = config(tx, key(body["run"], "run"))["run"]
    return {"run": run, "records": tx.counts(run)}


def event_counts(tx, body):
    fields(body, "run")
    run = config(tx, body["run"])["run"]
    counts = tx.event_counts(run)
    return {"run": run, "counts": counts, "total": sum(counts.values())}
