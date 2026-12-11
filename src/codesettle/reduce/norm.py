from fractions import Fraction

from codesettle.contracts import digest, scalar
from codesettle.reduce.encoding import contribution, evidence, signed

__all__ = [
    "signed",
    "affine_contribution",
    "step_factor",
    "basis",
    "compare",
    "partition",
    "metrics",
    "contributions",
]


def affine_contribution(card):
    """Reconstruct the block contribution from every adopted share.

    The old station protocol read the share at the smallest adopted
    coordinate and treated it as the contribution.  That only worked when
    the coordinate-1 worker answered; with a missing primary worker the
    earliest share is ``f(x_min)``, not ``f(1)``.  The affine reconstruction
    below is exact for any nonempty witness set of at least two coordinates
    and rejects cards whose shares disagree with one encoding.
    """
    return contribution(card)


# Backwards-compatible alias for callers that used the old recovery name.
native = affine_contribution


def step_factor(raw, cap):
    peak = max(map(abs, raw.values()), default=0)
    return Fraction(cap, peak) if peak > cap else Fraction(1)


def basis(plan, cards, recover=affine_contribution):
    ordered = sorted(cards, key=lambda card: plan["blocks"].index(card["block"]))
    sources = {card["block"]: card["stamp"] for card in ordered}
    # Fit each card once: the auditable encoding evidence carries the exact
    # signed f(1) contribution used by the step-wide scaling rule.
    encodings = {card["block"]: evidence(card) for card in ordered}
    if recover is affine_contribution:
        raw = {block: item["contribution"] for block, item in encodings.items()}
    else:
        raw = {card["block"]: recover(card) for card in ordered}
    factor = step_factor(raw, plan["cap"])
    deltas = {block: scalar(factor * value) for block, value in raw.items()}
    plan_data = {
        "run": plan["run"],
        "layout": plan["stamp"],
        "sources": sources,
        "encodings": encodings,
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
