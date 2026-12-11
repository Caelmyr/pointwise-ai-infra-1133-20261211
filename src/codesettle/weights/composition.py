"""Composition of a new prepared material with already-consumed tickets.

A step applies *one* exact ratio to every block's reconstructed
contribution (``reduce.norm.step_factor``).  A terminal consumes a block
ticket once; that ticket's effective delta can never be rewritten.

When later evidence changes the active cards and a new basis is prepared,
the new material may still drive the not-yet-installed blocks only if the
consumed tickets can be assembled with it into the same step update.  The
operational invariant is exact: for every installed block the consumed
ticket delta must equal the delta the candidate basis prescribes for that
block.  Comparing the effective deltas (rather than only the target
block) catches a mid-window factor change that leaves the target's number
coincidentally unchanged.
"""

from codesettle.contracts import ratio


def conflicts(proposal, receipts):
    """Return one mismatch record per installed block outside the basis."""
    result = []
    for block in sorted(receipts):
        receipt = receipts[block]
        consumed = ratio(receipt["delta"])
        prescribed = ratio(proposal["deltas"][block])
        if consumed != prescribed:
            result.append(
                {
                    "block": block,
                    "request": receipt["request"],
                    "receipt": receipt["token"],
                    "receipt_basis": receipt["basis"],
                    "consumed_delta": receipt["delta"],
                    "current_basis": proposal["stamp"],
                    "current_delta": proposal["deltas"][block],
                }
            )
    return result


def block_view(plan, proposal, receipts):
    rows = []
    for block in plan["blocks"]:
        receipt = receipts.get(block)
        current = proposal["deltas"][block]
        matches = receipt is None or ratio(receipt["delta"]) == ratio(current)
        rows.append(
            {
                "block": block,
                "installed": receipt is not None,
                "request": receipt["request"] if receipt else None,
                "receipt": receipt["token"] if receipt else None,
                "receipt_basis": receipt["basis"] if receipt else None,
                "consumed_delta": receipt["delta"] if receipt else None,
                "current_delta": current,
                "matches": matches,
            }
        )
    return rows
