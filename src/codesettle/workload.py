import random
import tracemalloc
from statistics import quantiles
from time import perf_counter

from codesettle.contracts import P, require
from codesettle.station import Station


def demo_plan(run="practice", blocks=None):
    blocks = ["embed", "head"] if blocks is None else blocks
    return {
        "run": run,
        "blocks": blocks,
        "base": dict.fromkeys(blocks, 10),
        "cap": 6,
        "parent": None,
        "workers": [{"worker": f"w{x}", "x": x} for x in (1, 2, 3, 4)],
    }


def encoded(block, target, revision=1, xs=(1, 2, 3), slope=3):
    return [
        {
            "block": block,
            "revision": revision,
            "worker": f"w{x}",
            "value": (target + slope * (x - 1)) % P,
        }
        for x in xs
    ]


def stage(station, plan, rows, chunks):
    call = station.dispatch
    run = plan["run"]
    call("declare", plan)
    for index, offset in enumerate(range(0, len(rows), chunks)):
        call(
            "submit",
            {"run": run, "packet": f"p{index}", "rows": rows[offset : offset + chunks]},
        )
    by_block = {}
    for row in rows:
        by_block.setdefault(row["block"], set()).add(row["worker"])
    for block, workers in by_block.items():
        call(
            "adopt",
            {"run": run, "block": block, "revision": 1, "workers": sorted(workers)},
        )
    return call("prepare", {"run": run})


def demo():
    station = Station(":memory:")
    try:
        plan = demo_plan()
        proposal = stage(station, plan, encoded("embed", 4) + encoded("head", -9), 2)
        receipts = [
            station.dispatch(
                "apply",
                {
                    "run": "practice",
                    "block": block,
                    "basis": proposal["stamp"],
                    "request": f"ticket-{block}",
                },
            )
            for block in plan["blocks"]
        ]
        return {
            "basis": proposal,
            "receipts": receipts,
            "checkpoint": station.dispatch("close", {"run": "practice"}),
        }
    finally:
        station.close()


def bench(count, rounds):
    require(
        2 <= count <= 256 and 2 <= rounds <= 30,
        "bench-size",
        "Use 2–256 blocks and 2–30 runs",
    )
    blocks = [f"b{i:03d}" for i in range(count)]
    plan = demo_plan(blocks=blocks)
    rows = [row for i, block in enumerate(blocks) for row in encoded(block, i % 27 - 13)]
    times = []
    tracemalloc.start()
    try:
        for _ in range(rounds):
            station = Station(":memory:")
            try:
                start = perf_counter()
                stage(station, plan, rows, 32)
                times.append(perf_counter() - start)
            finally:
                station.close()
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    return {
        "shares": len(rows),
        "runs": rounds,
        "p95_ms": round(quantiles(times, n=20, method="inclusive")[18] * 1000, 3),
        "shares_per_second": round(len(rows) * rounds / sum(times)),
        "peak_bytes": peak,
    }


def fuzz(seed, rounds):
    require(1 <= rounds <= 1000, "fuzz-size", "Use 1–1000 rounds")
    rng = random.Random(seed)
    plan = demo_plan()
    for trial in range(rounds):
        rows = [
            row
            for block in plan["blocks"]
            for row in encoded(
                block, rng.randrange(-P // 2 + 1, P // 2 + 1), slope=rng.randrange(P)
            )
        ]
        one, many = Station(":memory:"), Station(":memory:")
        try:
            expected = stage(one, plan, rows, len(rows))
            rng.shuffle(rows)
            actual = stage(many, plan, rows + rows[:1], rng.randrange(1, len(rows)))
            if actual != expected:
                return {"seed": seed, "rounds": rounds, "mismatch": trial}
        finally:
            one.close()
            many.close()
    return {"seed": seed, "rounds": rounds, "mismatch": None}
