from codesettle.contracts import digest, fields, require
from codesettle.layout.contracts import block_in, worker_x
from codesettle.reduce.encoding import fit_affine
from codesettle.wire.contracts import revision_for


def request(plan, body):
    fields(body, "run block revision workers")
    block = block_in(plan, body["block"])
    revision = revision_for(body["revision"])
    workers = body["workers"]
    require(
        isinstance(workers, list) and 2 <= len(workers) <= len(plan["workers"]),
        "worker-set",
        "A revision needs at least two distinct workers",
    )
    coords = {worker: worker_x(plan, worker) for worker in workers}
    require(len(coords) == len(workers), "worker-set", "Repeated worker in adoption")
    return block, revision, sorted(coords, key=coords.__getitem__)


def certificate(plan, block, revision, shares):
    coords = [
        {"worker": row["worker"], "x": row["x"], "value": row["value"]} for row in shares
    ]
    # Every adopted share must lie on the single affine encoding for this
    # block/revision.  A contradiction fails the adoption transaction before
    # the card is stored or becomes the active card.
    fit_affine({"block": block, "revision": revision, "nodes": coords})
    content = {
        "run": plan["run"],
        "manifest": plan["stamp"],
        "block": block,
        "revision": revision,
        "nodes": coords,
    }
    return dict(content, stamp=digest(content))


def permits_change(old, new):
    if old is None:
        return
    require(
        new["revision"] >= old["revision"],
        "old-revision",
        "Cannot adopt an older revision",
        409,
    )
    if new["revision"] == old["revision"]:
        before = {node["worker"] for node in old["nodes"]}
        after = {node["worker"] for node in new["nodes"]}
        require(
            before <= after, "lost-witness", "Current revision may only add witnesses", 409
        )


def summarize(card):
    return {
        "block": card["block"],
        "revision": card["revision"],
        "workers": [node["worker"] for node in card["nodes"]],
        "stamp": card["stamp"],
    }


def coverage(plan, card):
    workers = {node["worker"]: node["x"] for node in card["nodes"]}
    return {
        "block": card["block"],
        "stamp": card["stamp"],
        "revision": card["revision"],
        "selected": len(workers),
        "has_primary": 1 in workers.values(),
        "unselected": sorted(plan["workers"].keys() - workers.keys()),
    }


def origin_match(plan, card, block):
    require(
        card["manifest"] == plan["stamp"] and card["block"] == block,
        "source-scope",
        "Adoption card is outside this block's manifest",
        409,
    )
    return card


def compare_sources(left, right):
    earlier = {node["worker"]: node["value"] for node in left["nodes"]}
    later = {node["worker"]: node["value"] for node in right["nodes"]}
    return {
        "old_revision": left["revision"],
        "new_revision": right["revision"],
        "added": sorted(later.keys() - earlier.keys()),
        "removed": sorted(earlier.keys() - later.keys()),
        "changed": sorted(
            worker
            for worker in earlier.keys() & later.keys()
            if earlier[worker] != later[worker]
        ),
    }
