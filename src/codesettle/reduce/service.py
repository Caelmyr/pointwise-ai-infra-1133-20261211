from codesettle.adoption.service import active
from codesettle.contracts import fields
from codesettle.layout.service import config, open_step
from codesettle.reduce.norm import basis, compare


def calculate(tx, run):
    plan, cards = active(tx, run)
    return basis(plan, cards)


def inspect(tx, body):
    fields(body, "run")
    return calculate(tx, body["run"])


def prepare(tx, body):
    fields(body, "run")
    run = body["run"]
    proposal = calculate(tx, run)
    stamp = proposal["stamp"]
    previous = tx.get("basis", run, stamp)
    if previous is not None:
        return previous
    open_step(tx, run)
    tx.put("basis", run, stamp, proposal)
    tx.record(run, "prepared", {"stamp": stamp, "factor": proposal["factor"]})
    return proposal


def saved(tx, body):
    fields(body, "run stamp")
    from codesettle.logbook.schema import fingerprint

    plan = config(tx, body["run"])
    return tx.need("basis", plan["run"], fingerprint(body["stamp"]), "no-basis")


def difference(tx, body):
    fields(body, "run stamp")
    previous = saved(tx, body)
    current = calculate(tx, body["run"])
    return {
        "run": body["run"],
        "from": previous["stamp"],
        "to": current["stamp"],
        "changed": compare(previous, current),
    }


def details(tx, body):
    fields(body, "run block")
    from codesettle.layout.contracts import block_in

    plan = config(tx, body["run"])
    block = block_in(plan, body["block"])
    current = calculate(tx, plan["run"])
    return {
        "run": plan["run"],
        "block": block,
        "basis": current["stamp"],
        "contribution": current["raw"][block],
        "delta": current["deltas"][block],
        "factor": current["factor"],
        "encoding": current["encodings"][block],
        "source": current["sources"][block],
    }


def rows(tx, body):
    from codesettle.contracts import integer
    from codesettle.reduce.norm import partition

    fields(body, "run offset limit")
    plan = config(tx, body["run"])
    offset = integer(body["offset"], "offset", len(plan["blocks"]))
    limit = integer(body["limit"], "limit", 100, 1)
    current = calculate(tx, plan["run"])
    values = partition(plan, current, offset, limit)
    return {
        "run": plan["run"],
        "basis": current["stamp"],
        "rows": values,
        "next": offset + len(values),
        "complete": offset + len(values) == len(plan["blocks"]),
    }


def intensity(tx, body):
    from codesettle.reduce.norm import metrics

    fields(body, "run")
    plan = config(tx, body["run"])
    current = calculate(tx, plan["run"])
    return dict(metrics(plan, current), run=plan["run"], basis=current["stamp"])


def contribution_total(tx, body):
    from codesettle.contracts import require
    from codesettle.layout.contracts import block_in
    from codesettle.reduce.norm import contributions

    fields(body, "run blocks")
    plan = config(tx, body["run"])
    require(isinstance(body["blocks"], list), "blocks", "Expected a list of blocks")
    chosen = {block_in(plan, block) for block in body["blocks"]}
    current = calculate(tx, plan["run"])
    return dict(contributions(current, chosen), run=plan["run"], basis=current["stamp"])
