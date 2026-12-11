from codesettle.contracts import digest, ratio, require, scalar


def make(plan, by_block, seal=None):
    weights = {block: by_block[block]["weight"] for block in plan["blocks"]}
    receipts = {block: by_block[block]["token"] for block in plan["blocks"]}
    content = {
        "run": plan["run"],
        "manifest": plan["stamp"],
        "parent": plan["parent"],
        "weights": weights,
        "receipts": receipts,
    }
    if seal is not None:
        # The checkpoint is handed over under the evidence active at the
        # moment of sealing; these pins let the successor and auditors verify
        # that the immutable tickets assemble into that exact step material.
        content["seal_basis"] = seal["stamp"]
        content["factor"] = seal["factor"]
        content["sources"] = dict(seal["sources"])
    return dict(content, stamp=digest(content))


def required_blocks(plan, by_block):
    missing = sorted(set(plan["blocks"]) - set(by_block))
    require(
        not missing,
        "unfinished",
        f"Still missing weight blocks: {', '.join(missing)}",
        409,
    )


def changes(base, final):
    return {
        block: scalar(ratio(final["weights"][block]) - ratio(value))
        for block, value in base.items()
    }


def compare(left, right):
    common = sorted(left["weights"].keys() & right["weights"].keys())
    return {
        "left": left["stamp"],
        "right": right["stamp"],
        "left_only": sorted(left["weights"].keys() - right["weights"].keys()),
        "right_only": sorted(right["weights"].keys() - left["weights"].keys()),
        "moved": {
            block: scalar(ratio(right["weights"][block]) - ratio(left["weights"][block]))
            for block in common
            if left["weights"][block] != right["weights"][block]
        },
    }


def subset(card, blocks):
    return {
        "checkpoint": card["stamp"],
        "run": card["run"],
        "weights": {block: card["weights"][block] for block in blocks},
        "receipts": {block: card["receipts"][block] for block in blocks},
    }


def range_summary(final):
    values = {block: ratio(value) for block, value in final["weights"].items()}
    low, high = min(values.values()), max(values.values())
    return {
        "minimum": scalar(low),
        "maximum": scalar(high),
        "minimum_blocks": sorted(block for block, v in values.items() if v == low),
        "maximum_blocks": sorted(block for block, v in values.items() if v == high),
    }


def validate_receipts(card, by_block):
    invalid = []
    for block, ref in card["receipts"].items():
        receipt = by_block.get(block)
        if (
            receipt is None
            or receipt["token"] != ref
            or receipt["weight"] != card["weights"][block]
        ):
            invalid.append(block)
    return invalid
