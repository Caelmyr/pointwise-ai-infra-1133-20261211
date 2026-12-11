from codesettle.commit.checkpoint import changes, compare, make, required_blocks
from codesettle.contracts import Fault, fields, key
from codesettle.layout.contracts import block_in
from codesettle.layout.service import config
from codesettle.weights.composition import conflicts as composition_conflicts
from codesettle.weights.service import installed


def close(tx, body):
    fields(body, "run")
    plan = config(tx, body["run"])
    run = plan["run"]
    previous = tx.get("final", run, "head")
    if previous is not None:
        return previous
    by_block = installed(tx, run)
    required_blocks(plan, by_block)
    # The checkpoint must describe exactly the evidence adopted at sealing.
    # Tickets are immutable, so a revision landing after the last install but
    # before close can only be sealed when every consumed delta still matches
    # the current step material; otherwise refuse without writing a checkpoint.
    from codesettle.reduce.service import calculate

    seal = calculate(tx, run)
    mismatches = composition_conflicts(seal, by_block)
    if mismatches:
        raise Fault(
            "seal-evidence",
            "Installed tickets do not compose with the evidence adopted at close; "
            "the immutable weights cannot be rewritten",
            409,
            {"conflicts": mismatches, "basis": seal["stamp"]},
        )
    card = make(plan, by_block, seal)
    tx.put("final", run, "head", card)
    tx.record(run, "closed", {"stamp": card["stamp"]})
    return card


def checkpoint(tx, body):
    fields(body, "run")
    plan = config(tx, body["run"])
    return tx.need("final", plan["run"], "head", "no-checkpoint")


def certificate(tx, body):
    fields(body, "run block")
    plan = config(tx, body["run"])
    block = block_in(plan, body["block"])
    final = checkpoint(tx, {"run": body["run"]})
    row = tx.need("installed", plan["run"], block, "no-installation")
    return {"checkpoint": final["stamp"], "block": block, "receipt": row}


def effective(tx, body):
    fields(body, "run")
    plan = config(tx, body["run"])
    final = checkpoint(tx, body)
    return {
        "run": plan["run"],
        "checkpoint": final["stamp"],
        "deltas": changes(plan["base"], final),
    }


def checkpoint_diff(tx, body):
    fields(body, "from to")
    left = checkpoint(tx, {"run": body["from"]})
    right = checkpoint(tx, {"run": body["to"]})
    return compare(left, right)


def lineage(tx, body):
    fields(body, "run limit")
    from codesettle.contracts import integer

    run = key(body["run"], "run")
    limit = integer(body["limit"], "limit", 50, 1)
    ancestors = []
    while run is not None and len(ancestors) < limit:
        final = checkpoint(tx, {"run": run})
        ancestors.append({"run": run, "checkpoint": final["stamp"]})
        run = final["parent"]
    return {"ancestors": ancestors, "next": run}


def checkpoint_slice(tx, body):
    from codesettle.commit.checkpoint import subset
    from codesettle.contracts import integer

    fields(body, "run offset limit")
    plan = config(tx, body["run"])
    blocks = plan["blocks"]
    offset = integer(body["offset"], "offset", len(blocks))
    limit = integer(body["limit"], "limit", 100, 1)
    selected = blocks[offset : offset + limit]
    card = checkpoint(tx, {"run": plan["run"]})
    return dict(
        subset(card, selected),
        next=offset + len(selected),
        complete=offset + len(selected) == len(blocks),
    )


def checkpoint_range(tx, body):
    from codesettle.commit.checkpoint import range_summary

    card = checkpoint(tx, body)
    return dict(range_summary(card), checkpoint=card["stamp"], run=card["run"])


def reconcile(tx, body):
    from codesettle.commit.checkpoint import validate_receipts

    card = checkpoint(tx, body)
    by_block = installed(tx, card["run"])
    invalid = validate_receipts(card, by_block)
    return {
        "run": card["run"],
        "checkpoint": card["stamp"],
        "reconciled": not invalid,
        "mismatch": invalid,
        "count": len(card["receipts"]),
    }


def close_status(tx, body):
    fields(body, "run")
    plan = config(tx, body["run"])
    run = plan["run"]
    written = installed(tx, run)
    final = tx.get("final", run, "head")
    missing = sorted(set(plan["blocks"]) - written.keys())
    return {
        "run": run,
        "missing": missing,
        "installed": len(written),
        "checkpoint": final["stamp"] if final else None,
    }
