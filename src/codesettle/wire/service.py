from codesettle.contracts import fields, key, require
from codesettle.layout.service import config, open_step
from codesettle.wire.contracts import (
    clash,
    cover,
    entries,
    identity,
    packet_mark,
    selection,
)


def submit(tx, body):
    fields(body, "run packet rows")
    plan = config(tx, body["run"])
    run, packet = plan["run"], key(body["packet"], "packet")
    incoming = entries(plan, body["rows"])
    mark = packet_mark(run, packet, incoming)
    receipt = tx.get("parcel", run, packet)
    if receipt is not None:
        require(
            mark == receipt["stamp"],
            "packet-changed",
            "Packet ID already has other shares",
            409,
        )
        return receipt
    open_step(tx, run)
    admitted = []
    for token, row in sorted(incoming.items()):
        previous = tx.get("share", run, token)
        if clash(previous, row, token):
            tx.put("share", run, token, row)
            admitted.append(token)
    receipt = {
        "run": run,
        "packet": packet,
        "stamp": mark,
        "admitted": admitted,
        "received": len(incoming),
    }
    tx.put("parcel", run, packet, receipt)
    tx.record(run, "packet", {"id": packet, "new": len(admitted)})
    return receipt


def shares(tx, body):
    fields(body, "run block revision")
    plan = config(tx, body["run"])
    block, revision = body["block"], body["revision"]
    prefix = selection(plan, block, revision)
    collected = tx.prefix("share", plan["run"], prefix)
    return cover(plan, block, revision, collected)


def selected(tx, run, block, revision, workers):
    return [
        tx.need("share", run, identity(block, revision, worker), "no-share")
        for worker in workers
    ]


def parcel(tx, body):
    fields(body, "run packet")
    plan = config(tx, body["run"])
    return tx.need("parcel", plan["run"], key(body["packet"], "packet"), "no-packet")


def missing(tx, body):
    """Return the specific coordinates a transport retry should request."""
    from codesettle.wire.contracts import revision_for, transfer_plan

    fields(body, "run workers blocks revision")
    plan = config(tx, body["run"])
    run = plan["run"]
    revision = revision_for(body["revision"])
    coordinates = transfer_plan(plan, body["workers"], body["blocks"])
    pending = []
    for block, worker in coordinates:
        token = identity(block, revision, worker)
        if tx.get("share", run, token) is None:
            pending.append(
                {"block": block, "worker": worker, "x": plan["workers"][worker]}
            )
    return {
        "run": run,
        "revision": revision,
        "missing": pending,
        "checked": len(coordinates),
    }


def shipment(tx, body):
    from codesettle.wire.contracts import provenance

    note = parcel(tx, body)
    return {
        "run": note["run"],
        "packet": note["packet"],
        "stamp": note["stamp"],
        "inserted": provenance(note),
        "repeated": note["received"] - len(note["admitted"]),
    }


def census(tx, body):
    from collections import Counter

    from codesettle.wire.contracts import revision_for

    fields(body, "run revision")
    plan = config(tx, body["run"])
    revision = revision_for(body["revision"])
    workers = Counter(dict.fromkeys(plan["workers"], 0))
    counts = {}
    for block in plan["blocks"]:
        group = tx.prefix("share", plan["run"], selection(plan, block, revision))
        counts[block] = len(group)
        workers.update(row["worker"] for row in group)
    return {
        "run": plan["run"],
        "revision": revision,
        "by_worker": dict(workers),
        "by_block": counts,
        "total": sum(counts.values()),
    }
