from codesettle.contracts import Fault, fields, key, require
from codesettle.layout.contracts import blocks_for, manifest, permits_child


def declare(tx, body):
    fields(body, "run blocks workers cap base parent")
    run = key(body["run"], "run")
    if body["parent"] is None:
        config = manifest(body, body["base"])
    else:
        parent = key(body["parent"], "parent run")
        require(parent != run, "parent", "A step cannot depend on itself")
        require(body["base"] is None, "parent-base", "Supply the base through its parent")
        final = tx.need("final", parent, "head", "no-checkpoint")
        config = manifest(body, permits_child(final, blocks_for(body["blocks"])))
    old = tx.get("plan", run, "layout")
    if old is not None:
        require(old == config, "plan-changed", "Step manifest has changed", 409)
        return old
    tx.put("plan", run, "layout", config)
    tx.record(run, "declared", {"stamp": config["stamp"], "parent": config["parent"]})
    return config


def config(tx, run):
    return tx.need("plan", key(run, "run"), "layout", "no-step")


def open_step(tx, run):
    plan = config(tx, run)
    require(
        tx.get("final", run, "head") is None, "closed", "Checkpoint already sealed", 409
    )
    return plan


def describe(tx, body):
    fields(body, "run")
    run = body["run"]
    plan = config(tx, run)
    return {"manifest": plan, "closed": tx.get("final", run, "head") is not None}


def topology(tx, body):
    fields(body, "run worker")
    plan = config(tx, body["run"])
    worker = body["worker"]
    key(worker, "worker")
    if worker not in plan["workers"]:
        raise Fault("worker", f"Step has no worker called {worker}", 404)
    ordered = sorted(plan["workers"], key=plan["workers"].__getitem__)
    return {
        "run": plan["run"],
        "worker": worker,
        "x": plan["workers"][worker],
        "ordinal": ordered.index(worker),
        "blocks": plan["blocks"],
    }


def plans(tx, body):
    fields(body, "after limit")
    from codesettle.contracts import integer

    limit = integer(body["limit"], "limit", 100, 1)
    after = body["after"]
    if after:
        key(after, "after")
    else:
        require(after == "", "after", "Use an empty cursor at the first page")
    items = tx.plans(after, limit)
    return {"after": items[-1]["run"] if items else after, "plans": items}


def origin(tx, body):
    from codesettle.layout.contracts import origins

    fields(body, "run")
    return origins(config(tx, body["run"]))


def compare_layout(tx, body):
    from codesettle.layout.contracts import plan_delta

    fields(body, "from to")
    left, right = config(tx, body["from"]), config(tx, body["to"])
    return dict(plan_delta(left, right), source=left["stamp"], target=right["stamp"])


def base_slice(tx, body):
    from codesettle.contracts import integer

    fields(body, "run offset limit")
    plan = config(tx, body["run"])
    end = len(plan["blocks"])
    start = integer(body["offset"], "offset", end)
    limit = integer(body["limit"], "limit", 100, 1)
    names = plan["blocks"][start : start + limit]
    return {
        "run": plan["run"],
        "manifest": plan["stamp"],
        "weights": {name: plan["base"][name] for name in names},
        "next": start + len(names),
        "complete": start + len(names) == end,
    }
