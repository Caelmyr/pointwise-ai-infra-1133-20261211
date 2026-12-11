from codesettle.contracts import Fault, fields, key, require
from codesettle.layout.contracts import block_in
from codesettle.layout.service import config, open_step
from codesettle.reduce.service import calculate
from codesettle.weights.composition import block_view, conflicts as composition_conflicts
from codesettle.weights.tray import application, receipt, repeat, totals


def installed(tx, run):
    return {row["block"]: row for row in tx.prefix("installed", run, "")}


def readiness(tx, plan, proposal):
    """The worker's source and the step snapshot must still be current."""
    live = calculate(tx, plan["run"])
    require(
        live["stamp"] == proposal["stamp"],
        "stale-basis",
        "Prepare the currently adopted evidence before installing",
        409,
    )
    return live


def apply(tx, body):
    fields(body, "run block basis request")
    plan = config(tx, body["run"])
    run = plan["run"]
    block, stamp, request = application(plan, body)
    previous = tx.get("apply", run, request)
    if previous is not None:
        return repeat(previous, block, stamp)
    open_step(tx, run)
    by_block = installed(tx, run)
    require(
        block not in by_block,
        "installed",
        "This block already has an installation receipt",
        409,
    )
    proposal = tx.need("basis", run, stamp, "no-basis")
    live = readiness(tx, plan, proposal)
    mismatches = composition_conflicts(live, by_block)
    if mismatches:
        raise Fault(
            "basis-composition",
            "The new material cannot form one step update with the consumed tickets; "
            "continue from material matching every installed block or wait for a "
            "window with no consumed tickets",
            409,
            {"conflicts": mismatches, "basis": live["stamp"]},
        )
    row = receipt(plan, request, block, proposal)
    tx.put("installed", run, block, row)
    tx.put("apply", run, request, row)
    tx.record(
        run, "installed", {"block": block, "request": request, "delta": row["delta"]}
    )
    return row


def composition(tx, body):
    """Verdict: can the current prepared material continue the installed step?"""
    fields(body, "run")
    plan = config(tx, body["run"])
    run = plan["run"]
    proposal = calculate(tx, run)
    by_block = installed(tx, run)
    mismatches = composition_conflicts(proposal, by_block)
    return {
        "run": run,
        "basis": proposal["stamp"],
        "factor": proposal["factor"],
        "compatible": not mismatches,
        "conflicts": mismatches,
        "blocks": block_view(plan, proposal, by_block),
    }


def receipt_lookup(tx, body):
    fields(body, "run request")
    run = config(tx, body["run"])["run"]
    return tx.need("apply", run, key(body["request"], "request"), "no-installation")


def state(tx, body):
    fields(body, "run")
    plan = config(tx, body["run"])
    return dict(totals(plan, installed(tx, plan["run"])), run=plan["run"])


def block_state(tx, body):
    fields(body, "run block")
    plan = config(tx, body["run"])
    block = block_in(plan, body["block"])
    row = tx.get("installed", plan["run"], block)
    return {
        "run": plan["run"],
        "block": block,
        "weight": row["weight"] if row else plan["base"][block],
        "receipt": row,
    }


def applied_totals(tx, body):
    from codesettle.weights.tray import installation_totals

    fields(body, "run")
    plan = config(tx, body["run"])
    by_block = installed(tx, plan["run"])
    return dict(installation_totals(list(by_block.values())), run=plan["run"])


def applied_bases(tx, body):
    from codesettle.weights.tray import group_by_basis

    fields(body, "run")
    run = config(tx, body["run"])["run"]
    return {"run": run, "bases": group_by_basis(installed(tx, run).values())}


def receipt_page(tx, body):
    from codesettle.contracts import integer
    from codesettle.weights.tray import public_receipts

    fields(body, "run offset limit")
    run = config(tx, body["run"])["run"]
    applied = list(installed(tx, run).values())
    offset = integer(body["offset"], "offset", len(applied))
    limit = integer(body["limit"], "limit", 100, 1)
    items = public_receipts(applied, offset, limit)
    return {
        "run": run,
        "receipts": items,
        "next": offset + len(items),
        "complete": offset + len(items) == len(applied),
    }


def installation_origin(tx, body):
    fields(body, "run block")
    plan = config(tx, body["run"])
    block = block_in(plan, body["block"])
    run = plan["run"]
    row = tx.need("installed", run, block, "no-installation")
    proposal = tx.need("basis", run, row["basis"], "no-basis")
    source = tx.need("adopted", run, row["source"], "no-adoption")
    return {
        "run": run,
        "block": block,
        "receipt": row["token"],
        "factor": proposal["factor"],
        "raw": proposal["raw"][block],
        "revision": source["revision"],
        "workers": [node["worker"] for node in source["nodes"]],
    }
