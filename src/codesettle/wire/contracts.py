from codesettle.contracts import P, digest, fields, integer, key, require
from codesettle.layout.contracts import block_in, worker_x

MAX_ROWS = 8192
MAX_REVISIONS = 10**9


def identity(block, revision, worker):
    return f"{block}/{revision}/{worker}"


def revision_for(value):
    return integer(value, "revision", MAX_REVISIONS, 1)


def entries(plan, rows):
    require(
        isinstance(rows, list) and 1 <= len(rows) <= MAX_ROWS,
        "packet-size",
        "Packet must contain 1 to 8192 shares",
    )
    items = {}
    for row in rows:
        fields(row, "block revision worker value")
        block = block_in(plan, row["block"])
        revision = revision_for(row["revision"])
        worker = row["worker"]
        x = worker_x(plan, worker)
        value = integer(row["value"], "residue", P - 1)
        token = identity(block, revision, worker)
        normalized = {
            "block": block,
            "revision": revision,
            "worker": worker,
            "x": x,
            "value": value,
        }
        require(
            token not in items or items[token] == normalized,
            "share-clash",
            f"Two values in this packet for {token}",
            409,
        )
        items[token] = normalized
    return items


def packet_mark(run, packet, rows):
    return digest({"run": run, "packet": key(packet, "packet"), "shares": rows})


def selection(plan, block, revision):
    block_in(plan, block)
    revision_for(revision)
    return f"{block}/{revision}/"


def cover(plan, block, revision, shares):
    return {
        "run": plan["run"],
        "block": block,
        "revision": revision,
        "shares": sorted(shares, key=lambda row: row["x"]),
        "waiting": sorted(set(plan["workers"]) - {row["worker"] for row in shares}),
    }


def clash(previous, item, token):
    require(
        previous is None or previous == item,
        "share-clash",
        f"Share already registered with a different value for {token}",
        409,
    )
    return previous is None


def transfer_plan(plan, workers, blocks):
    require(isinstance(workers, list) and workers, "workers", "Give at least one worker")
    require(isinstance(blocks, list) and blocks, "blocks", "Give at least one block")
    by_coord = {worker: worker_x(plan, worker) for worker in workers}
    block_set = {block_in(plan, block) for block in blocks}
    return [
        (block, worker)
        for block in sorted(block_set)
        for worker in sorted(by_coord, key=by_coord.__getitem__)
    ]


def provenance(receipt):
    return [
        {"block": block, "revision": int(revision), "worker": worker}
        for block, revision, worker in (token.split("/") for token in receipt["admitted"])
    ]
