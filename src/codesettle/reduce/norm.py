from fractions import Fraction

from codesettle.contracts import P, digest, scalar


def signed(residue):
    return residue if residue <= P // 2 else residue - P


def native(card):
    """Primary worker station protocol. The native target has coordinate 1."""
    return signed(card["nodes"][0]["value"])


def step_factor(raw, cap):
    peak = max(map(abs, raw.values()), default=0)
    return Fraction(cap, peak) if peak > cap else Fraction(1)


def basis(plan, cards, recover):
    sources = {card["block"]: card["stamp"] for card in cards}
    raw = {card["block"]: recover(card) for card in cards}
    factor = step_factor(raw, plan["cap"])
    deltas = {block: scalar(factor * value) for block, value in raw.items()}
    plan_data = {
        "run": plan["run"],
        "layout": plan["stamp"],
        "sources": sources,
        "raw": raw,
        "factor": scalar(factor),
        "deltas": deltas,
    }
    return dict(plan_data, stamp=digest(plan_data))


def compare(left, right):
    raw_changed = [
        block for block, value in left["raw"].items() if right["raw"][block] != value
    ]
    source_changed = [
        block
        for block, value in left["sources"].items()
        if right["sources"][block] != value
    ]
    delta_changed = [
        block for block, value in left["deltas"].items() if right["deltas"][block] != value
    ]
    return {
        "reconstructed": raw_changed,
        "evidence": source_changed,
        "effective": delta_changed,
        "factor_changed": left["factor"] != right["factor"],
    }


def partition(plan, proposal, offset, limit):
    blocks = plan["blocks"][offset : offset + limit]
    return [
        {
            "block": block,
            "raw": proposal["raw"][block],
            "delta": proposal["deltas"][block],
            "source": proposal["sources"][block],
        }
        for block in blocks
    ]


def metrics(plan, proposal):
    raw = proposal["raw"]
    peak = max(map(abs, raw.values()))
    peaks = sorted(block for block, value in raw.items() if abs(value) == peak)
    polarity = {"positive": [], "negative": [], "zero": []}
    for block, value in raw.items():
        group = "positive" if value > 0 else "negative" if value < 0 else "zero"
        polarity[group].append(block)
    return {
        "peak": peak,
        "peak_blocks": peaks,
        "factor": proposal["factor"],
        "capped": peak > plan["cap"],
        "cap": plan["cap"],
        "polarity": polarity,
    }


def contributions(proposal, blocks):
    from codesettle.contracts import ratio

    raw_total = sum(proposal["raw"][block] for block in blocks)
    deltas = [ratio(proposal["deltas"][block]) for block in blocks]
    return {
        "raw_total": raw_total,
        "effective_total": scalar(sum(deltas)),
        "effective_magnitude": scalar(sum(map(abs, deltas))),
        "count": len(blocks),
    }
