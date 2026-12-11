#!/usr/bin/env python3
"""Reproduce the revision-window (missing-source shift) operations.

This driver drives the *existing* CodeSettle CLI over real on-disk SQLite
cabinets.  Every action is a fresh ``python -m codesettle`` process, so the
"disk reopen" checks are genuine restarts and the original installation
tickets come back under their original request numbers.

Cabinets, all built from ``fixtures/revision-window.json`` unless noted:

* ``wait``       - wait for the whole window (initial + late facts) before any
                   installation, then install both blocks from the final
                   material and seal an inheritable checkpoint.
* ``first``      - the chosen normal rollout strategy: install the leading
                   ``embed`` block on the sufficient revision-1 evidence
                   first; when ``late`` arrives the rescaled head revision
                   makes the new material incompatible with the consumed
                   embed ticket, so continuation is refused without a ticket
                   or weight change.
* ``compatible`` - same evidence-first shape with ``compatible_late``; the
                   late revision stays composable with the embed ticket, so
                   head is installed and the step seals at the close-time
                   evidence (embed 14, head 25).
* ``alias``      - use ``fixtures/alias-window.json`` ``right`` as the
                   initial packet in a new cabinet and contrast the old
                   earliest-coordinate summary with the exact affine
                   contribution (correct embed contribution is 5).

Usage:
    python3 scripts/revision_window.py [--workdir var/revision-window]
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "fixtures"
DEFAULT_WORKDIR = ROOT / "var" / "revision-window"

CHOSEN_STRATEGY = (
    "evidence-first: adopt the current cards, prepare the whole-step material, "
    "install the leading block once the evidence is consistent; every later "
    "basis is admitted for remaining blocks only when it composes exactly with "
    "the consumed tickets"
)


class ScenarioError(RuntimeError):
    pass


def load_fixture(name):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def clean_db(path: Path):
    for suffix in ("", "-wal", "-shm"):
        candidate = Path(str(path) + suffix)
        try:
            candidate.unlink()
        except FileNotFoundError:
            pass


class Cabinet:
    def __init__(self, workdir: Path, name: str):
        self.name = name
        self.db = workdir / f"{name}.sqlite"
        clean_db(self.db)
        self.checks = []
        self.facts = {}

    def check(self, condition, name, detail=None):
        record = {"name": name, "ok": bool(condition), "detail": detail}
        self.checks.append(record)
        if not condition:
            raise ScenarioError(f"[{self.name}] check failed: {name}: {detail}")
        return detail

    def cli(self, action, body, expect_fault=None):
        env = dict(os.environ)
        env["PYTHONPATH"] = str(ROOT / "src")
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        proc = subprocess.run(
            [
                sys.executable,
                "-m",
                "codesettle",
                "--db",
                str(self.db),
                action,
                json.dumps(body, ensure_ascii=False),
            ],
            cwd=str(ROOT),
            env=env,
            capture_output=True,
            text=True,
            timeout=60,
        )
        stdout = proc.stdout.strip()
        stderr = proc.stderr.strip()
        out = json.loads(stdout) if stdout else None
        err = json.loads(stderr) if stderr else None
        if expect_fault is None:
            if proc.returncode != 0:
                raise ScenarioError(
                    f"[{self.name}] {action} unexpectedly failed "
                    f"rc={proc.returncode}: {stderr or stdout}"
                )
            return out
        if proc.returncode == 0 or err is None:
            raise ScenarioError(
                f"[{self.name}] {action} expected fault {expect_fault}, "
                f"but succeeded: {stdout}"
            )
        if err.get("error") != expect_fault:
            raise ScenarioError(
                f"[{self.name}] {action} expected fault {expect_fault}, "
                f"got {err.get('error')}: {err}"
            )
        return err

    def call(self, action, **body):
        return self.cli(action, body)

    def fault(self, code, action, **body):
        return self.cli(action, body, expect_fault=code)

    def report(self):
        return {
            "db": str(self.db.relative_to(ROOT))
            if str(self.db).startswith(str(ROOT))
            else str(self.db),
            "checks": self.checks,
            "facts": self.facts,
            "all_checks_passed": all(item["ok"] for item in self.checks),
        }


def legacy_summary(step, rows, workers=("w2", "w3")):
    """Mirror the old workbench rule: signed value at the earliest adopted x."""
    by_block = {}
    for row in rows:
        if row["worker"] not in workers:
            continue
        by_block.setdefault(row["block"], []).append(row)
    raw = {}
    for block, items in by_block.items():
        earliest = min(items, key=lambda r: _x(step, r["worker"]))
        value = earliest["value"] % 65537
        raw[block] = value if value <= 32768 else value - 65537
    cap = step["cap"]
    peak = max(abs(v) for v in raw.values())
    from fractions import Fraction

    factor = Fraction(cap, peak) if peak > cap else Fraction(1)
    deltas = {b: _scalar(factor * v) for b, v in raw.items()}
    return {"raw": raw, "factor": _scalar(factor), "deltas": deltas}


def _x(step, worker):
    return next(w["x"] for w in step["workers"] if w["worker"] == worker)


def _scalar(value):
    return value.numerator if value.denominator == 1 else str(value)


def run_wait(workdir, fx):
    cab = Cabinet(workdir, "wait")
    step = fx["step"]
    cab.call("declare", **step)
    cab.call("submit", run="batch", packet="initial", rows=fx["initial"])
    cab.call("adopt", run="batch", block="embed", revision=1, workers=["w2", "w3"])
    cab.call("adopt", run="batch", block="head", revision=1, workers=["w2", "w3"])
    first = cab.call("prepare", run="batch")
    cab.check(
        first["raw"] == {"embed": 4, "head": 6},
        "wait: revision-1 affine contributions",
        first["raw"],
    )
    cab.check(first["factor"] == 1 and first["deltas"] == {"embed": 4, "head": 6},
               "wait: within cap means no scaling", first["deltas"])

    cab.call("submit", run="batch", packet="late", rows=fx["late"])
    cab.call("adopt", run="batch", block="embed", revision=1,
             workers=["w2", "w3", "w4"])
    cab.call("adopt", run="batch", block="head", revision=2,
             workers=["w2", "w3", "w4"])
    basis = cab.call("prepare", run="batch")
    cab.check(basis["raw"] == {"embed": 4, "head": 8}, "wait: final raw contributions",
              basis["raw"])
    cab.check(basis["factor"] == "3/4"
              and basis["deltas"] == {"embed": 3, "head": 6},
              "wait: one exact 3/4 ratio for both blocks", basis["deltas"])
    cab.check(basis["encodings"]["embed"]["contribution"] == 4
              and basis["encodings"]["embed"]["slope"] == 2
              and basis["encodings"]["embed"]["intercept"] == 2,
              "wait: embed encoding f(x)=2x+2", basis["encodings"]["embed"])
    cab.check(basis["encodings"]["head"]["contribution"] == 8
              and basis["encodings"]["head"]["slope"] == 4
              and basis["encodings"]["head"]["intercept"] == 4,
              "wait: head revision 2 encoding f(x)=4x+4",
              basis["encodings"]["head"])
    comp = cab.call("composition", run="batch")
    cab.check(comp["compatible"] is True, "wait: no consumed tickets yet", comp)

    embed = cab.call("apply", run="batch", block="embed", basis=basis["stamp"],
                     request="wait-embed")
    head = cab.call("apply", run="batch", block="head", basis=basis["stamp"],
                    request="wait-head")
    cab.check((embed["delta"], embed["weight"]) == (3, 13),
              "wait: embed installed 10+3=13 (real receipt)", embed)
    cab.check((head["delta"], head["weight"]) == (6, 26),
              "wait: head installed 20+6=26 (real receipt)", head)

    checkpoint = cab.call("close", run="batch")
    cab.check(checkpoint["weights"] == {"embed": 13, "head": 26},
              "wait: checkpoint weights match close-time evidence",
              checkpoint["weights"])
    cab.check(checkpoint["seal_basis"] == basis["stamp"]
              and checkpoint["sources"] == basis["sources"],
              "wait: checkpoint pins close-time basis and adoption cards",
              {"seal_basis": checkpoint.get("seal_basis"),
               "basis": basis["stamp"]})

    # Every CLI call above is a fresh process; re-query the disk cabinet.
    state = cab.call("state", run="batch")
    cab.check(state["weights"] == {"embed": 13, "head": 26}
              and state["installed"] == ["embed", "head"],
              "wait: weights survive process restart on disk", state)
    re_embed = cab.call("receipt-lookup", run="batch", request="wait-embed")
    re_head = cab.call("receipt-lookup", run="batch", request="wait-head")
    cab.check(re_embed["token"] == embed["token"] and re_embed["weight"] == 13
              and re_embed["basis"] == basis["stamp"],
              "wait: original embed ticket returns by request number", re_embed)
    cab.check(re_head["token"] == head["token"] and re_head["weight"] == 26,
              "wait: original head ticket returns by request number", re_head)
    reopened_cp = cab.call("checkpoint", run="batch")
    cab.check(reopened_cp["stamp"] == checkpoint["stamp"],
              "wait: sealed checkpoint returns with same stamp after restart")
    reconcile = cab.call("reconcile", run="batch")
    cab.check(reconcile["reconciled"] and reconcile["count"] == 2,
              "wait: checkpoint reconciles against disk receipts", reconcile)
    effective = cab.call("effective", run="batch")
    cab.check(effective["deltas"] == {"embed": 3, "head": 6},
              "wait: inheritable effective changes", effective["deltas"])

    child_step = dict(step)
    child_step.update(run="batch-child", parent="batch", base=None)
    child = cab.call("declare", **child_step)
    cab.check(child["base"] == {"embed": 13, "head": 26},
              "wait: successor step inherits checkpoint weights", child["base"])
    cab.facts = {
        "strategy": "wait-for-window",
        "basis_stamp": basis["stamp"],
        "checkpoint_stamp": checkpoint["stamp"],
        "weights": checkpoint["weights"],
        "receipt_tokens": {"embed": embed["token"], "head": head["token"]},
        "child_base": child["base"],
    }
    return cab.report()


def run_first(workdir, fx):
    cab = Cabinet(workdir, "first")
    step = fx["step"]
    cab.call("declare", **step)
    cab.call("submit", run="batch", packet="initial", rows=fx["initial"])
    cab.call("adopt", run="batch", block="embed", revision=1, workers=["w2", "w3"])
    cab.call("adopt", run="batch", block="head", revision=1, workers=["w2", "w3"])
    first = cab.call("prepare", run="batch")
    cab.check(first["raw"] == {"embed": 4, "head": 6} and first["factor"] == 1,
              "first: initial consistent material within cap", first)

    early = cab.call("apply", run="batch", block="embed", basis=first["stamp"],
                     request="early-embed")
    cab.check((early["delta"], early["weight"]) == (4, 14),
              "first: leading embed installed early at 10+4=14", early)
    early_again = cab.call("receipt-lookup", run="batch", request="early-embed")
    cab.check(early_again["token"] == early["token"],
              "first: ticket is consumable once and retrievable")

    cab.call("submit", run="batch", packet="late", rows=fx["late"])
    cab.call("adopt", run="batch", block="embed", revision=1,
             workers=["w2", "w3", "w4"])
    cab.call("adopt", run="batch", block="head", revision=2,
             workers=["w2", "w3", "w4"])
    basis = cab.call("prepare", run="batch")
    cab.check(basis["raw"] == {"embed": 4, "head": 8}
              and basis["factor"] == "3/4"
              and basis["deltas"] == {"embed": 3, "head": 6},
              "first: late revision rescales the whole step to 3/4", basis)

    comp = cab.call("composition", run="batch")
    cab.check(comp["compatible"] is False,
              "first: new material is incompatible with consumed embed ticket", comp)
    conflicts = comp["conflicts"]
    cab.check(len(conflicts) == 1 and conflicts[0]["block"] == "embed"
              and conflicts[0]["consumed_delta"] == 4
              and conflicts[0]["current_delta"] == 3,
              "first: conflict names the installed block whose ratio moved "
              "(head's target delta stayed 6)", conflicts)

    rejected = cab.fault("basis-composition", "apply", run="batch", block="head",
                         basis=basis["stamp"], request="late-head")
    cab.check(any(c["block"] == "embed" for c in rejected.get("conflicts", [])),
              "first: rejection payload carries the composition conflict", rejected)

    missing_ticket = cab.fault("no-installation", "receipt-lookup", run="batch",
                               request="late-head")
    cab.check(missing_ticket["error"] == "no-installation",
              "first: rejected continuation left no late-head ticket", missing_ticket)

    state = cab.call("state", run="batch")
    cab.check(state["weights"] == {"embed": 14, "head": 20}
              and state["installed"] == ["embed"] and state["pending"] == ["head"],
              "first: rejection changed neither the ticket nor any weight", state)

    unchanged = cab.call("receipt-lookup", run="batch", request="early-embed")
    cab.check(unchanged["token"] == early["token"] and unchanged["weight"] == 14
              and unchanged["basis"] == first["stamp"]
              and unchanged["delta"] == 4,
              "first: original embed ticket returned unchanged after rejection "
              "and process restart", unchanged)

    status = cab.call("close-status", run="batch")
    cab.check(status["missing"] == ["head"] and status["installed"] == 1
              and status["checkpoint"] is None,
              "first: step cannot seal while head is missing", status)
    cab.fault("unfinished", "close", run="batch")
    cab.fault("no-checkpoint", "checkpoint", run="batch")

    cab.facts = {
        "strategy": CHOSEN_STRATEGY,
        "early_embed_weight": 14,
        "early_embed_ticket": early["token"],
        "late_basis": basis["stamp"],
        "rejected_request": "late-head",
        "final_state": state,
        "delivery_impact": (
            "embed was physically delivered early at weight 14 from revision-1 "
            "evidence; the late head revision 2 raises the whole-step peak to 8 "
            "and applies the 3/4 ratio to embed too (its correct current delta "
            "is 3). The consumed embed ticket already carries delta 4, so the "
            "station refuses head continuation and sealing instead of mixing "
            "two ratios into one step. No head ticket is written and embed "
            "stays 14."
        ),
        "wait_counterfactual": {
            "cabinet": "wait",
            "weights": {"embed": 13, "head": 26},
            "checkpoint": "see wait.checkpoint_stamp",
        },
    }
    return cab.report()


def run_compatible(workdir, fx):
    cab = Cabinet(workdir, "compatible")
    step = fx["step"]
    cab.call("declare", **step)
    cab.call("submit", run="batch", packet="initial", rows=fx["initial"])
    cab.call("adopt", run="batch", block="embed", revision=1, workers=["w2", "w3"])
    cab.call("adopt", run="batch", block="head", revision=1, workers=["w2", "w3"])
    first = cab.call("prepare", run="batch")
    early = cab.call("apply", run="batch", block="embed", basis=first["stamp"],
                     request="compat-embed")
    cab.check((early["delta"], early["weight"]) == (4, 14),
              "compatible: early embed receipt weight 14", early)

    cab.call("submit", run="batch", packet="compatible-late",
             rows=fx["compatible_late"])
    cab.call("adopt", run="batch", block="embed", revision=1,
             workers=["w2", "w3", "w4"])
    cab.call("adopt", run="batch", block="head", revision=2,
             workers=["w2", "w3", "w4"])
    basis = cab.call("prepare", run="batch")
    cab.check(basis["raw"] == {"embed": 4, "head": 5} and basis["factor"] == 1
              and basis["deltas"] == {"embed": 4, "head": 5},
              "compatible: late head encoding f(x)=4x+1 contributes 5, "
              "peak stays within cap so no scaling", basis)
    cab.check(basis["encodings"]["head"]["slope"] == 4
              and basis["encodings"]["head"]["intercept"] == 1
              and basis["encodings"]["head"]["contribution"] == 5,
              "compatible: head revision 2 fit evidence",
              basis["encodings"]["head"])

    comp = cab.call("composition", run="batch")
    cab.check(comp["compatible"] is True,
              "compatible: new material composes with consumed embed ticket", comp)
    embed_view = next(b for b in comp["blocks"] if b["block"] == "embed")
    cab.check(embed_view["consumed_delta"] == 4
              and embed_view["current_delta"] == 4 and embed_view["matches"],
              "compatible: embed delta unchanged across the revision window",
              embed_view)

    head = cab.call("apply", run="batch", block="head", basis=basis["stamp"],
                    request="compat-head")
    cab.check((head["delta"], head["weight"]) == (5, 25),
              "compatible: head installed 20+5=25 from revision 2", head)

    checkpoint = cab.call("close", run="batch")
    cab.check(checkpoint["weights"] == {"embed": 14, "head": 25},
              "compatible: sealed weights are embed 14 / head 25",
              checkpoint["weights"])
    cab.check(checkpoint["sources"]["embed"] == basis["sources"]["embed"]
              and checkpoint["sources"]["head"] == basis["sources"]["head"]
              and checkpoint["seal_basis"] == basis["stamp"],
              "compatible: checkpoint conforms to close-time adopted evidence",
              checkpoint.get("sources"))
    reconcile = cab.call("reconcile", run="batch")
    cab.check(reconcile["reconciled"], "compatible: reconcile passes", reconcile)

    state = cab.call("state", run="batch")
    cab.check(state["weights"] == {"embed": 14, "head": 25},
              "compatible: disk weights after fresh processes", state)
    e_ticket = cab.call("receipt-lookup", run="batch", request="compat-embed")
    h_ticket = cab.call("receipt-lookup", run="batch", request="compat-head")
    cab.check(e_ticket["token"] == early["token"] and e_ticket["basis"] == first["stamp"]
              and h_ticket["token"] == head["token"] and h_ticket["basis"] == basis["stamp"],
              "compatible: both original tickets return by number after restart",
              {"embed": e_ticket, "head": h_ticket})
    effective = cab.call("effective", run="batch")
    cab.check(effective["deltas"] == {"embed": 4, "head": 5},
              "compatible: exact effective changes preserved", effective["deltas"])

    child_step = dict(step)
    child_step.update(run="compat-child", parent="batch", base=None)
    child = cab.call("declare", **child_step)
    cab.check(child["base"] == {"embed": 14, "head": 25},
              "compatible: successor inherits {embed:14, head:25}", child["base"])

    cab.facts = {
        "strategy": "evidence-first with compatible late revision",
        "weights": checkpoint["weights"],
        "checkpoint_stamp": checkpoint["stamp"],
        "receipt_tokens": {"embed": early["token"], "head": head["token"]},
        "child_base": child["base"],
    }
    return cab.report()


def run_alias(workdir, fx, alias):
    cab = Cabinet(workdir, "alias")
    step = fx["step"]
    cab.call("declare", **step)
    cab.call("submit", run="batch", packet=alias["packet"], rows=alias["right"])
    cab.call("adopt", run="batch", block="embed", revision=1, workers=["w2", "w3"])
    cab.call("adopt", run="batch", block="head", revision=1, workers=["w2", "w3"])

    inspected = cab.call("inspect", run="batch")
    cab.check(inspected["raw"] == {"embed": 5, "head": 6},
              "alias/right: exact affine contributions are embed=5, head=6",
              inspected["raw"])
    cab.check(inspected["encodings"]["embed"]["slope"] == 1
              and inspected["encodings"]["embed"]["intercept"] == 4
              and inspected["encodings"]["embed"]["contribution"] == 5,
              "alias/right: embed encoding f(x)=x+4, f(1)=5",
              inspected["encodings"]["embed"])
    basis = cab.call("prepare", run="batch")
    cab.check(basis["factor"] == 1 and basis["deltas"] == {"embed": 5, "head": 6},
              "alias/right: cap 6 not exceeded, no scaling", basis["deltas"])
    embed = cab.call("apply", run="batch", block="embed", basis=basis["stamp"],
                     request="alias-embed")
    cab.check((embed["delta"], embed["weight"]) == (5, 15),
              "alias/right: correct embed installation is 10+5=15 (old rule gave 14)",
              embed)
    head = cab.call("apply", run="batch", block="head", basis=basis["stamp"],
                    request="alias-head")
    cab.check((head["delta"], head["weight"]) == (6, 26),
              "alias/right: head installation 20+6=26", head)
    checkpoint = cab.call("close", run="batch")
    cab.check(checkpoint["weights"] == {"embed": 15, "head": 26},
              "alias/right: complete correct checkpoint", checkpoint["weights"])

    legacy_initial = legacy_summary(step, fx["initial"])
    legacy_right = legacy_summary(step, alias["right"])
    cab.check(legacy_initial == legacy_right == {
        "raw": {"embed": 6, "head": 9},
        "factor": "2/3",
        "deltas": {"embed": 4, "head": 6},
    }, "alias: old earliest-coordinate summaries are identical for both materials",
        {"initial": legacy_initial, "right": legacy_right})
    cab.facts = {
        "old_workbench": {
            "rule": "signed value of the earliest coordinate in the adoption card",
            "initial_summary": legacy_initial,
            "right_summary": legacy_right,
            "wrong_embed_weight_for_right": 14,
        },
        "affine_fixed": {
            "initial": {"raw": {"embed": 4, "head": 6}, "factor": 1,
                        "deltas": {"embed": 4, "head": 6},
                        "embed_weight": 14},
            "right": {"raw": {"embed": 5, "head": 6}, "factor": 1,
                      "deltas": {"embed": 5, "head": 6},
                      "embed_weight": 15},
            "checkpoint_weights": checkpoint["weights"],
        },
    }
    return cab.report()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workdir", default=str(DEFAULT_WORKDIR),
                        help="directory for the on-disk cabinet SQLite files")
    args = parser.parse_args(argv)
    workdir = Path(args.workdir)
    workdir.mkdir(parents=True, exist_ok=True)

    fx = load_fixture("revision-window.json")
    alias = load_fixture("alias-window.json")

    results = {}
    failure = None
    for name, runner in (
        ("wait", run_wait),
        ("first", run_first),
        ("compatible", run_compatible),
        ("alias", run_alias),
    ):
        print(f"== running cabinet: {name} ==", flush=True)
        try:
            results[name] = runner(workdir, fx, alias) if name == "alias" \
                else runner(workdir, fx)
            passed = sum(1 for c in results[name]["checks"] if c["ok"])
            print(f"   {name}: {passed}/{len(results[name]['checks'])} checks passed",
                  flush=True)
        except ScenarioError as exc:
            failure = str(exc)
            print(f"   {name}: FAILED: {exc}", file=sys.stderr, flush=True)
            results[name] = {"error": str(exc),
                             "checks": getattr(exc, "checks", [])}
            break

    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "python": sys.version.split()[0],
        "root": str(ROOT),
        "chosen_strategy": CHOSEN_STRATEGY,
        "impact": {
            "wait": "Delivers one coherent step after the window closes: "
                    "embed 13 (+3 under 3/4) and head 26 (+6); inheritable "
                    "checkpoint {embed:13, head:26}.",
            "first_late": "Delivers embed early at 14; the late head revision 2 "
                          "forces the shared 3/4 ratio and would change embed's "
                          "effective delta to 3, so the consumed embed ticket "
                          "cannot compose with the new material. Head "
                          "continuation and close are refused; no new ticket, "
                          "embed stays 14.",
            "compatible_late": "Early embed 14 stays valid; compatible head "
                               "revision 2 contributes 5 (factor 1), head lands "
                               "at 25 and the step seals {embed:14, head:25}.",
            "alias_right": "Old earliest-coordinate rule emits the same material "
                           "for revision-window initial and alias right (embed "
                           "delta 4 -> weight 14); exact affine recovery gives "
                           "the right case embed contribution 5 -> weight 15.",
        },
        "cabinets": results,
        "all_ok": failure is None and all(
            cab.get("all_checks_passed", False) for cab in results.values()
        ) and len(results) == 4,
    }
    report_path = workdir / "report.json"
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2),
                           encoding="utf-8")
    print(f"report written to {report_path}")
    if failure is not None or not report["all_ok"]:
        print("REVISION WINDOW REPRODUCTION FAILED", file=sys.stderr)
        return 1
    print("ALL REVISION-WINDOW CHECKS PASSED")
    for name, cab in results.items():
        facts = cab.get("facts", {})
        if "weights" in facts:
            print(f"  {name}: weights={facts['weights']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
