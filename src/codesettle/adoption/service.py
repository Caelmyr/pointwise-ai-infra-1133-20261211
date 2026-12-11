from codesettle.adoption.stamp import certificate, permits_change, request, summarize
from codesettle.contracts import fields, integer, require
from codesettle.layout.contracts import block_in
from codesettle.layout.service import config, open_step
from codesettle.wire.service import selected


def adopt(tx, body):
    plan = config(tx, body.get("run")) if isinstance(body, dict) else config(tx, None)
    block, revision, workers = request(plan, body)
    run = plan["run"]
    nodes = selected(tx, run, block, revision, workers)
    card = certificate(plan, block, revision, nodes)
    old = tx.get("active", run, block)
    if old == card:
        return card
    open_step(tx, run)
    permits_change(old, card)
    tx.put("adopted", run, card["stamp"], card)
    tx.upsert("active", run, block, card)
    tx.record(run, "adopted", summarize(card))
    return card


def active(tx, run):
    plan = config(tx, run)
    current = tx.prefix("active", run, "")
    present = {card["block"] for card in current}
    missing = sorted(set(plan["blocks"]) - present)
    require(not missing, "pending-blocks", f"Unadopted blocks: {', '.join(missing)}", 409)
    return plan, current


def scope(tx, body):
    fields(body, "run")
    plan = config(tx, body["run"])
    notes = [summarize(card) for card in tx.prefix("active", plan["run"], "")]
    return {
        "run": plan["run"],
        "current": notes,
        "pending": sorted(set(plan["blocks"]) - {note["block"] for note in notes}),
    }


def history(tx, body):
    fields(body, "run block after limit")
    plan = config(tx, body["run"])
    block = block_in(plan, body["block"])
    after = integer(body["after"], "event cursor", 2**63 - 1)
    limit = integer(body["limit"], "limit", 100, 1)
    notes = tx.block_history(plan["run"], block, after, limit)
    return {
        "run": plan["run"],
        "block": block,
        "history": notes,
        "after": notes[-1]["seq"] if notes else after,
    }


def source(tx, body):
    from codesettle.adoption.stamp import origin_match
    from codesettle.logbook.schema import fingerprint

    fields(body, "run block stamp")
    plan = config(tx, body["run"])
    block = block_in(plan, body["block"])
    card = tx.need("adopted", plan["run"], fingerprint(body["stamp"]), "no-adoption")
    return origin_match(plan, card, block)


def change(tx, body):
    """Display which workers and values changed since a prior adoption."""
    from codesettle.adoption.stamp import compare_sources

    fields(body, "run block stamp")
    previous = source(tx, body)
    current = tx.need("active", previous["run"], previous["block"], "no-adoption")
    return dict(
        compare_sources(previous, current),
        block=previous["block"],
        previous=previous["stamp"],
        current=current["stamp"],
    )


def witness_coverage(tx, body):
    from codesettle.adoption.stamp import coverage

    fields(body, "run")
    plan = config(tx, body["run"])
    cards = tx.prefix("active", plan["run"], "")
    items = [coverage(plan, card) for card in cards]
    return {
        "run": plan["run"],
        "cards": items,
        "minimum_selected": min((item["selected"] for item in items), default=0),
        "unadopted": sorted(set(plan["blocks"]) - {item["block"] for item in items}),
    }
