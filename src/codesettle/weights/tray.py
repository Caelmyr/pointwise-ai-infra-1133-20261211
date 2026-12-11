from codesettle.contracts import digest, fields, key, ratio, require, scalar
from codesettle.layout.contracts import block_in
from codesettle.logbook.schema import fingerprint


def application(plan, body):
    fields(body, "run block basis request")
    return (
        block_in(plan, body["block"]),
        fingerprint(body["basis"]),
        key(body["request"], "request"),
    )


def receipt(plan, request, block, proposal):
    delta = proposal["deltas"][block]
    before = plan["base"][block]
    payload = {
        "run": plan["run"],
        "request": request,
        "block": block,
        "basis": proposal["stamp"],
        "source": proposal["sources"][block],
        "before": before,
        "delta": delta,
        "weight": scalar(ratio(before) + ratio(delta)),
    }
    return dict(payload, token=digest(payload))


def repeat(old, block, basis):
    require(
        (old["block"], old["basis"]) == (block, basis),
        "apply-id-changed",
        "Installation request already has a different block or basis",
        409,
    )
    return old


def materialized(plan, by_block):
    return {
        block: by_block[block]["weight"] if block in by_block else plan["base"][block]
        for block in plan["blocks"]
    }


def totals(plan, by_block):
    ready = sorted(by_block)
    return {
        "weights": materialized(plan, by_block),
        "installed": ready,
        "pending": sorted(set(plan["blocks"]) - set(ready)),
    }


def installation_totals(rows):
    amounts = [ratio(row["delta"]) for row in rows]
    return {
        "applied": len(amounts),
        "positive": sum(value > 0 for value in amounts),
        "negative": sum(value < 0 for value in amounts),
        "change": scalar(sum(amounts)),
        "magnitude": scalar(sum(map(abs, amounts))),
    }


def group_by_basis(rows):
    groups = {}
    for row in rows:
        groups.setdefault(row["basis"], []).append(row["block"])
    return [
        {"basis": stamp, "blocks": sorted(blocks)}
        for stamp, blocks in sorted(groups.items())
    ]


def public_receipts(rows, offset, limit):
    selected = rows[offset : offset + limit]
    return [
        {
            "request": row["request"],
            "block": row["block"],
            "token": row["token"],
            "delta": row["delta"],
            "basis": row["basis"],
        }
        for row in selected
    ]
