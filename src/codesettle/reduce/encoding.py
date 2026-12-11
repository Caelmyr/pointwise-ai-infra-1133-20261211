"""One affine encoding per block revision, evaluated at manifest coordinates.

A block under a fixed revision is encoded by a single function
``f(x) = a*x + b (mod 65537)``.  Every adopted worker share is
``f(x_worker)`` where ``x_worker`` is the coordinate fixed by the step
manifest.  The block contribution is ``f(1)`` rendered as the signed
residue in ``-32768..32768``.

The reconstruction uses only the shares named by the block's current
adoption card and verifies that *all* of them fit one affine function.
With two distinct coordinates the line is uniquely determined; a third
disagreeing share is a contradictory encoding and must never reach
installation.
"""

from codesettle.contracts import P, Fault, require

SIGNED_HALF = P // 2  # 32768


def signed(residue):
    """Map a field residue to the canonical ``-32768..32768`` range."""
    residue %= P
    return residue if residue <= SIGNED_HALF else residue - P


def _points(card):
    nodes = card["nodes"]
    require(
        isinstance(nodes, list) and len(nodes) >= 2,
        "encoding-witnesses",
        "An adoption card needs at least two worker shares to reconstruct an encoding",
        409,
    )
    points = sorted((int(node["x"]), int(node["value"])) for node in nodes)
    coordinates = [x for x, _ in points]
    require(
        len(set(coordinates)) == len(coordinates),
        "encoding-coordinate",
        "Adopted shares must use distinct manifest coordinates",
        409,
    )
    return points


def fit_affine(card):
    """Return ``(slope a, intercept b)`` in the field, verifying every share."""
    points = _points(card)
    (x1, v1), (x2, v2) = points[0], points[1]
    dx = (x2 - x1) % P
    # Manifest coordinates are 1..P-1 and unique, so dx is nonzero modulo P.
    require(dx != 0, "encoding-coordinate", "Reconstruction coordinates collide", 409)
    slope = ((v2 - v1) % P) * pow(dx, -1, P) % P
    intercept = (v1 - slope * x1) % P
    for x, value in points[2:]:
        if (slope * x + intercept) % P != value % P:
            raise Fault(
                "encoding-conflict",
                f"Block {card.get('block')} revision {card.get('revision')} "
                "adopted shares cannot come from one affine encoding",
                409,
                {
                    "block": card.get("block"),
                    "revision": card.get("revision"),
                    "fitted": {"slope": slope, "intercept": intercept},
                    "conflicting": [
                        {"x": x, "value": value}
                        for x, value in points
                        if (slope * x + intercept) % P != value % P
                    ],
                },
            )
    return slope, intercept


def contribution(card):
    """The block contribution ``f(1)`` as a signed integer."""
    slope, intercept = fit_affine(card)
    return signed(slope + intercept)


def evidence(card):
    """Auditable reconstruction facts for one adoption card."""
    slope, intercept = fit_affine(card)
    ordered = sorted(card["nodes"], key=lambda node: node["x"])
    return {
        "block": card["block"],
        "revision": card["revision"],
        "slope": slope,
        "intercept": intercept,
        "contribution": signed(slope + intercept),
        "witnesses": [node["worker"] for node in ordered],
        "coordinates": [node["x"] for node in ordered],
    }
