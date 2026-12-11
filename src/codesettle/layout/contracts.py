from codesettle.contracts import P, digest, fields, integer, key, ratio, require, scalar

MAX_BLOCKS = 256
MAX_WORKERS = 32
MAX_WEIGHT = 10**12


def blocks_for(items):
    require(
        isinstance(items, list) and 1 <= len(items) <= MAX_BLOCKS,
        "blocks",
        "Expected a nonempty list of block names",
    )
    names = [key(item, "block") for item in items]
    require(len(set(names)) == len(names), "blocks", "Duplicate weight block")
    return sorted(names)


def nodes_for(items):
    require(
        isinstance(items, list) and 2 <= len(items) <= MAX_WORKERS,
        "workers",
        "Expected at least two declared workers",
    )
    result = {}
    coords = set()
    for item in items:
        fields(item, "worker x")
        worker = key(item["worker"], "worker")
        x = integer(item["x"], "worker coordinate", P - 1, 1)
        require(
            worker not in result and x not in coords,
            "workers",
            "Worker names and coordinates must each be unique",
        )
        result[worker] = x
        coords.add(x)
    return result


def limit_for(value):
    return integer(value, "step cap", (P - 1) // 2, 1)


def starting_weights(weights, blocks):
    require(
        isinstance(weights, dict) and set(weights) == set(blocks),
        "weights",
        "Base weights must cover the declared block set",
    )
    return {
        block: integer(weights[block], "base weight", MAX_WEIGHT, -MAX_WEIGHT)
        for block in blocks
    }


def manifest(body, weights):
    run = key(body["run"], "run")
    blocks = blocks_for(body["blocks"])
    config = {
        "run": run,
        "blocks": blocks,
        "workers": nodes_for(body["workers"]),
        "cap": limit_for(body["cap"]),
        "parent": body["parent"],
        "base": starting_weights(weights, blocks) if body["parent"] is None else weights,
    }
    return dict(config, stamp=digest(config))


def block_in(config, block):
    key(block, "block")
    require(block in config["blocks"], "block", f"Block {block} is not in this step", 404)
    return block


def worker_x(config, worker):
    key(worker, "worker")
    require(worker in config["workers"], "worker", f"No worker {worker} in this step", 404)
    return config["workers"][worker]


def permits_child(parent, blocks):
    require(
        set(parent["weights"]) == set(blocks),
        "parent-shape",
        "A successor must keep the checkpoint's weight blocks",
        409,
    )
    return {block: parent["weights"][block] for block in blocks}


def origins(plan):
    weights = list(map(ratio, plan["base"].values()))
    return {
        "run": plan["run"],
        "layout": plan["stamp"],
        "primary": next((name for name, x in plan["workers"].items() if x == 1), None),
        "wire_capacity": len(plan["workers"]) * len(plan["blocks"]),
        "weight_range": [scalar(min(weights)), scalar(max(weights))],
    }


def plan_delta(left, right):
    old, new = set(left["blocks"]), set(right["blocks"])
    left_workers, right_workers = left["workers"], right["workers"]
    common = sorted(left_workers.keys() & right_workers.keys())
    return {
        "added_blocks": sorted(new - old),
        "removed_blocks": sorted(old - new),
        "added_workers": sorted(right_workers.keys() - left_workers.keys()),
        "removed_workers": sorted(left_workers.keys() - right_workers.keys()),
        "moved_workers": {
            name: [left_workers[name], right_workers[name]]
            for name in common
            if left_workers[name] != right_workers[name]
        },
        "cap": [left["cap"], right["cap"]],
    }
