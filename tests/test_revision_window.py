"""Regression coverage for missing-source shifts and revision windows.

The fixture ``fixtures/revision-window.json`` drives the exact operator
window from the task: revision-1 cards without the coordinate-1 worker,
an early ``embed`` installation, a legal ``late`` supplement that expands
embed's same revision and moves head to revision 2, and the
``compatible_late`` variant that stays composable with the consumed ticket.

The end-to-end script ``scripts/revision_window.py`` is itself executed by
one of these tests through the real CLI and on-disk SQLite cabinets.
"""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from threading import Thread
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from codesettle.contracts import Fault
from codesettle.httpd import CounterHTTP
from codesettle.reduce.encoding import contribution
from codesettle.station import Station

REPO = Path(__file__).resolve().parents[1]
FIXTURES = REPO / "fixtures"
SCRIPT = REPO / "scripts" / "revision_window.py"

REVISION_WINDOW = json.loads((FIXTURES / "revision-window.json").read_text("utf-8"))
ALIAS_WINDOW = json.loads((FIXTURES / "alias-window.json").read_text("utf-8"))
STEP = REVISION_WINDOW["step"]


def legacy_earliest_summary(step, rows, workers=("w2", "w3")):
    """The old workbench rule: earliest-coordinate share substituted as raw."""
    by_block = {}
    coords = {w["worker"]: w["x"] for w in step["workers"]}
    for row in rows:
        if row["worker"] in workers:
            by_block.setdefault(row["block"], []).append(row)
    raw = {}
    for block, items in by_block.items():
        first = min(items, key=lambda row: coords[row["worker"]])
        residue = first["value"] % 65537
        raw[block] = residue if residue <= 32768 else residue - 65537
    peak = max(abs(value) for value in raw.values())
    from fractions import Fraction

    factor = Fraction(step["cap"], peak) if peak > step["cap"] else Fraction(1)

    def scalar(value):
        return value.numerator if value.denominator == 1 else str(value)

    return {"raw": raw, "factor": scalar(factor),
            "deltas": {b: scalar(factor * v) for b, v in raw.items()}}


class RevisionWindowCore(unittest.TestCase):
    def setUp(self):
        self.station = Station(":memory:")
        self.addCleanup(self.station.close)
        self.c = self.station.dispatch

    def declare_step(self, step=None):
        self.c("declare", step or STEP)

    def submit(self, packet, rows):
        return self.c("submit", {"run": "batch", "packet": packet, "rows": rows})

    def adopt(self, block, revision, workers):
        return self.c(
            "adopt",
            {"run": "batch", "block": block, "revision": revision,
             "workers": list(workers)},
        )

    def initial_revision_one(self):
        self.declare_step()
        self.submit("initial", REVISION_WINDOW["initial"])
        self.adopt("embed", 1, ["w2", "w3"])
        self.adopt("head", 1, ["w2", "w3"])

    def test_affine_recovery_without_primary_worker(self):
        self.initial_revision_one()
        basis = self.c("prepare", {"run": "batch"})
        # embed: (2,6),(3,8) -> f(x)=2x+2 -> f(1)=4
        # head:  (2,9),(3,12) -> f(x)=3x+3 -> f(1)=6
        self.assertEqual(basis["raw"], {"embed": 4, "head": 6})
        self.assertEqual(basis["factor"], 1)
        self.assertEqual(basis["deltas"], {"embed": 4, "head": 6})
        self.assertEqual(
            basis["encodings"]["embed"],
            {
                "block": "embed", "revision": 1, "slope": 2, "intercept": 2,
                "contribution": 4, "witnesses": ["w2", "w3"],
                "coordinates": [2, 3],
            },
        )
        self.assertEqual(basis["encodings"]["head"]["contribution"], 6)
        details = self.c("details", {"run": "batch", "block": "embed"})
        self.assertEqual(details["contribution"], 4)
        self.assertEqual(details["delta"], 4)
        self.assertEqual(details["encoding"]["slope"], 2)
        self.assertEqual(details["source"], basis["sources"]["embed"])

    def test_signed_contribution_boundary_and_wide_coordinates(self):
        card = {
            "block": "b", "revision": 1,
            "nodes": [
                {"worker": "lo", "x": 1, "value": 32769},
                {"worker": "hi", "x": 65536, "value": 32769},
            ],
        }
        self.assertEqual(contribution(card), -32768)
        line = {
            "block": "b", "revision": 1,
            "nodes": [
                {"worker": "lo", "x": 1, "value": 1},
                {"worker": "hi", "x": 65536, "value": 65536},
            ],
        }
        self.assertEqual(contribution(line), 1)
        bad = {
            "block": "b", "revision": 1,
            "nodes": [
                {"worker": "a", "x": 1, "value": 0},
                {"worker": "b", "x": 2, "value": 0},
                {"worker": "c", "x": 3, "value": 1},
            ],
        }
        with self.assertRaises(Fault) as caught:
            contribution(bad)
        self.assertEqual(caught.exception.code, "encoding-conflict")

    def test_contradictory_adoption_is_rolled_back_and_never_active(self):
        self.declare_step()
        self.submit(
            "bad",
            [
                {"block": "embed", "revision": 1, "worker": "w2", "value": 6},
                {"block": "embed", "revision": 1, "worker": "w3", "value": 8},
                {"block": "embed", "revision": 1, "worker": "w4", "value": 999},
            ],
        )
        with self.assertRaises(Fault) as caught:
            self.adopt("embed", 1, ["w2", "w3", "w4"])
        self.assertEqual(caught.exception.code, "encoding-conflict")
        # Arrival is recorded (the transport did its job), but no card is active.
        shares = self.c(
            "shares", {"run": "batch", "block": "embed", "revision": 1}
        )
        self.assertEqual(len(shares["shares"]), 3)
        scope = self.c("scope", {"run": "batch"})
        self.assertEqual(scope["current"], [])
        self.assertEqual(scope["pending"], ["embed", "head"])
        with self.assertRaises(Fault) as prepare_error:
            self.c("prepare", {"run": "batch"})
        self.assertEqual(prepare_error.exception.code, "pending-blocks")

    def test_same_facts_are_order_split_and_resend_invariant(self):
        rows = REVISION_WINDOW["initial"] + REVISION_WINDOW["late"]

        one = Station(":memory:")
        self.addCleanup(one.close)
        one.dispatch("declare", STEP)
        one.dispatch("submit", {"run": "batch", "packet": "all", "rows": rows})
        one.dispatch("adopt", {"run": "batch", "block": "embed", "revision": 1,
                               "workers": ["w2", "w3", "w4"]})
        one.dispatch("adopt", {"run": "batch", "block": "head", "revision": 2,
                               "workers": ["w2", "w3", "w4"]})
        expected = one.dispatch("prepare", {"run": "batch"})

        two = Station(":memory:")
        self.addCleanup(two.close)
        two.dispatch("declare", STEP)
        shuffled = list(reversed(rows))
        for index, offset in enumerate(range(0, len(shuffled), 2)):
            chunk = shuffled[offset : offset + 2]
            two.dispatch("submit", {"run": "batch", "packet": f"c{index}",
                                     "rows": chunk})
        # Exact resend of one registered packet and an overlapping duplicate row.
        two.dispatch("submit", {"run": "batch", "packet": "c0",
                                 "rows": shuffled[:2]})
        two.dispatch("submit", {"run": "batch", "packet": "dup",
                               "rows": [rows[0], rows[0]]})
        # Adoption worker order is irrelevant; coordinates sort the card.
        two.dispatch("adopt", {"run": "batch", "block": "head", "revision": 2,
                                "workers": ["w4", "w2", "w3"]})
        two.dispatch("adopt", {"run": "batch", "block": "embed", "revision": 1,
                                "workers": ["w4", "w3", "w2"]})
        actual = two.dispatch("prepare", {"run": "batch"})
        self.assertEqual(actual, expected)

    def test_late_incompatible_continuation_is_refused_without_ticket(self):
        self.initial_revision_one()
        first = self.c("prepare", {"run": "batch"})
        early = self.c(
            "apply",
            {"run": "batch", "block": "embed", "basis": first["stamp"],
             "request": "early-embed"},
        )
        self.assertEqual((early["delta"], early["weight"]), (4, 14))

        self.submit("late", REVISION_WINDOW["late"])
        self.adopt("embed", 1, ["w2", "w3", "w4"])
        self.adopt("head", 2, ["w2", "w3", "w4"])
        basis = self.c("prepare", {"run": "batch"})
        self.assertEqual(basis["raw"], {"embed": 4, "head": 8})
        self.assertEqual(basis["factor"], "3/4")
        self.assertEqual(basis["deltas"], {"embed": 3, "head": 6})

        verdict = self.c("composition", {"run": "batch"})
        self.assertFalse(verdict["compatible"])
        self.assertEqual(
            verdict["conflicts"],
            [
                {
                    "block": "embed",
                    "request": "early-embed",
                    "receipt": early["token"],
                    "receipt_basis": first["stamp"],
                    "consumed_delta": 4,
                    "current_basis": basis["stamp"],
                    "current_delta": 3,
                }
            ],
        )

        with self.assertRaises(Fault) as raised:
            self.c("apply", {"run": "batch", "block": "head",
                             "basis": basis["stamp"], "request": "late-head"})
        self.assertEqual(raised.exception.code, "basis-composition")
        self.assertEqual(raised.exception.extra["conflicts"][0]["block"], "embed")

        state = self.c("state", {"run": "batch"})
        self.assertEqual(state["weights"], {"embed": 14, "head": 20})
        self.assertEqual(state["installed"], ["embed"])
        self.assertEqual(state["pending"], ["head"])
        self.assertEqual(
            self.c("receipt-lookup", {"run": "batch", "request": "early-embed"})[
                "token"],
            early["token"],
        )
        with self.assertRaises(Fault) as missing:
            self.c("receipt-lookup", {"run": "batch", "request": "late-head"})
        self.assertEqual(missing.exception.code, "no-installation")
        with self.assertRaises(Fault) as close_error:
            self.c("close", {"run": "batch"})
        self.assertEqual(close_error.exception.code, "unfinished")
        status = self.c("close-status", {"run": "batch"})
        self.assertEqual(status["missing"], ["head"])
        self.assertIsNone(status["checkpoint"])
        counts = self.c("event-counts", {"run": "batch"})["counts"]
        self.assertEqual(counts["installed"], 1)
        self.assertNotIn("closed", counts)

    def test_compatible_late_allows_continuation_seal_and_inheritance(self):
        self.initial_revision_one()
        first = self.c("prepare", {"run": "batch"})
        early = self.c(
            "apply",
            {"run": "batch", "block": "embed", "basis": first["stamp"],
             "request": "compat-embed"},
        )
        self.assertEqual(early["weight"], 14)

        self.submit("compatible-late", REVISION_WINDOW["compatible_late"])
        self.adopt("embed", 1, ["w2", "w3", "w4"])
        self.adopt("head", 2, ["w2", "w3", "w4"])
        basis = self.c("prepare", {"run": "batch"})
        # head rev2: (2,9),(3,13),(4,17) -> f(x)=4x+1 -> f(1)=5
        self.assertEqual(basis["raw"], {"embed": 4, "head": 5})
        self.assertEqual(basis["factor"], 1)
        self.assertEqual(basis["deltas"], {"embed": 4, "head": 5})

        verdict = self.c("composition", {"run": "batch"})
        self.assertTrue(verdict["compatible"])
        head = self.c(
            "apply",
            {"run": "batch", "block": "head", "basis": basis["stamp"],
             "request": "compat-head"},
        )
        self.assertEqual((head["delta"], head["weight"]), (5, 25))

        checkpoint = self.c("close", {"run": "batch"})
        self.assertEqual(checkpoint["weights"], {"embed": 14, "head": 25})
        self.assertEqual(checkpoint["seal_basis"], basis["stamp"])
        self.assertEqual(checkpoint["sources"], basis["sources"])
        self.assertTrue(self.c("reconcile", {"run": "batch"})["reconciled"])
        self.assertEqual(
            self.c("effective", {"run": "batch"})["deltas"],
            {"embed": 4, "head": 5},
        )

        child_step = dict(STEP)
        child_step.update(run="batch-child", parent="batch", base=None)
        child = self.c("declare", child_step)
        self.assertEqual(child["base"], {"embed": 14, "head": 25})


class CloseTimeEvidenceTests(unittest.TestCase):
    def _installed_both_at_revision_one(self, station):
        c = station.dispatch
        c("declare", STEP)
        c("submit", {"run": "batch", "packet": "initial",
                     "rows": REVISION_WINDOW["initial"]})
        c("adopt", {"run": "batch", "block": "embed", "revision": 1,
                    "workers": ["w2", "w3"]})
        c("adopt", {"run": "batch", "block": "head", "revision": 1,
                    "workers": ["w2", "w3"]})
        basis = c("prepare", {"run": "batch"})
        embed = c("apply", {"run": "batch", "block": "embed",
                            "basis": basis["stamp"], "request": "all-embed"})
        head = c("apply", {"run": "batch", "block": "head",
                           "basis": basis["stamp"], "request": "all-head"})
        return basis, embed, head

    def test_revision_after_full_install_matching_evidence_can_seal(self):
        station = Station(":memory:")
        self.addCleanup(station.close)
        c = station.dispatch
        basis, embed, head = self._installed_both_at_revision_one(station)

        # A same-revision witness expansion that confirms the same encoding.
        c("submit", {"run": "batch", "packet": "embed-w4", "rows": [
            {"block": "embed", "revision": 1, "worker": "w4", "value": 10}]})
        expanded = c("adopt", {"run": "batch", "block": "embed", "revision": 1,
                               "workers": ["w2", "w3", "w4"]})
        renewed = c("prepare", {"run": "batch"})
        self.assertEqual(renewed["deltas"], basis["deltas"])

        checkpoint = c("close", {"run": "batch"})
        self.assertEqual(checkpoint["weights"], {"embed": 14, "head": 26})
        self.assertEqual(checkpoint["sources"]["embed"], expanded["stamp"])
        self.assertEqual(checkpoint["seal_basis"], renewed["stamp"])
        self.assertTrue(c("reconcile", {"run": "batch"})["reconciled"])
        # Original tickets are untouched and still resolve by their numbers.
        self.assertEqual(
            c("receipt-lookup", {"run": "batch", "request": "all-embed"})["token"],
            embed["token"],
        )
        self.assertEqual(
            c("receipt-lookup", {"run": "batch", "request": "all-head"})["token"],
            head["token"],
        )

    def test_revision_after_full_install_mismatching_evidence_blocks_seal(self):
        station = Station(":memory:")
        self.addCleanup(station.close)
        c = station.dispatch
        _, _, head = self._installed_both_at_revision_one(station)

        c("submit", {"run": "batch", "packet": "compatible-late",
                     "rows": REVISION_WINDOW["compatible_late"]})
        c("adopt", {"run": "batch", "block": "embed", "revision": 1,
                    "workers": ["w2", "w3", "w4"]})
        c("adopt", {"run": "batch", "block": "head", "revision": 2,
                    "workers": ["w2", "w3", "w4"]})
        basis = c("prepare", {"run": "batch"})
        # Head's current effective delta is 5 while its consumed ticket is 6.
        self.assertEqual(basis["deltas"]["head"], 5)
        verdict = c("composition", {"run": "batch"})
        self.assertFalse(verdict["compatible"])
        self.assertEqual(verdict["conflicts"][0]["block"], "head")

        with self.assertRaises(Fault) as raised:
            c("close", {"run": "batch"})
        self.assertEqual(raised.exception.code, "seal-evidence")

        with self.assertRaises(Fault) as no_cp:
            c("checkpoint", {"run": "batch"})
        self.assertEqual(no_cp.exception.code, "no-checkpoint")
        state = c("state", {"run": "batch"})
        self.assertEqual(state["weights"], {"embed": 14, "head": 26})
        stored_head = c("receipt-lookup", {"run": "batch", "request": "all-head"})
        self.assertEqual(stored_head["token"], head["token"])
        self.assertEqual(stored_head["delta"], 6)
        self.assertEqual(
            c("event-counts", {"run": "batch"})["counts"].get("closed", 0), 0
        )


class DiskRestartAndAliasTests(unittest.TestCase):
    def _cli(self, db, action, body):
        env = dict(os.environ, PYTHONPATH=str(REPO / "src"),
                   PYTHONDONTWRITEBYTECODE="1")
        proc = subprocess.run(
            [sys.executable, "-m", "codesettle", "--db", str(db), action,
             json.dumps(body)],
            cwd=str(REPO), env=env, capture_output=True, text=True, timeout=60,
        )
        if proc.returncode != 0:
            self.fail(f"CLI {action} failed: {proc.stderr}\n{proc.stdout}")
        return json.loads(proc.stdout)

    def test_compatible_branch_tickets_and_checkpoint_survive_restart(self):
        with tempfile.TemporaryDirectory() as temp:
            db = Path(temp) / "window.sqlite"
            disk = Station(db)
            try:
                c = disk.dispatch
                c("declare", STEP)
                c("submit", {"run": "batch", "packet": "initial",
                             "rows": REVISION_WINDOW["initial"]})
                c("adopt", {"run": "batch", "block": "embed", "revision": 1,
                            "workers": ["w2", "w3"]})
                c("adopt", {"run": "batch", "block": "head", "revision": 1,
                            "workers": ["w2", "w3"]})
                first = c("prepare", {"run": "batch"})
                early = c("apply", {"run": "batch", "block": "embed",
                                    "basis": first["stamp"],
                                    "request": "compat-embed"})
                c("submit", {"run": "batch", "packet": "compatible-late",
                             "rows": REVISION_WINDOW["compatible_late"]})
                c("adopt", {"run": "batch", "block": "embed", "revision": 1,
                           "workers": ["w2", "w3", "w4"]})
                c("adopt", {"run": "batch", "block": "head", "revision": 2,
                           "workers": ["w2", "w3", "w4"]})
                basis = c("prepare", {"run": "batch"})
                head = c("apply", {"run": "batch", "block": "head",
                                   "basis": basis["stamp"],
                                   "request": "compat-head"})
                checkpoint = c("close", {"run": "batch"})
                expected_cp = checkpoint["stamp"]
                expected_e = early["token"]
                expected_h = head["token"]
            finally:
                disk.close()

            # Reopen in-process exactly as a restart would.
            reopened = Station(db)
            try:
                self.assertEqual(
                    reopened.dispatch("state", {"run": "batch"})["weights"],
                    {"embed": 14, "head": 25},
                )
                self.assertEqual(
                    reopened.dispatch("receipt-lookup",
                                      {"run": "batch", "request": "compat-embed"})[
                        "token"],
                    expected_e,
                )
                self.assertEqual(
                    reopened.dispatch("receipt-lookup",
                                      {"run": "batch", "request": "compat-head"})[
                        "token"],
                    expected_h,
                )
                self.assertEqual(
                    reopened.dispatch("checkpoint", {"run": "batch"})["stamp"],
                    expected_cp,
                )
                self.assertTrue(
                    reopened.dispatch("reconcile", {"run": "batch"})["reconciled"]
                )
            finally:
                reopened.close()

            # And through fresh CLI processes (the same entry the operator uses).
            state = self._cli(db, "state", {"run": "batch"})
            self.assertEqual(state["weights"], {"embed": 14, "head": 25})
            ticket = self._cli(db, "receipt-lookup",
                               {"run": "batch", "request": "compat-head"})
            self.assertEqual(ticket["token"], expected_h)
            cp = self._cli(db, "checkpoint", {"run": "batch"})
            self.assertEqual(cp["stamp"], expected_cp)

    def test_alias_right_material_differs_from_legacy_summary(self):
        station = Station(":memory:")
        self.addCleanup(station.close)
        c = station.dispatch
        c("declare", STEP)
        c("submit", {"run": "batch", "packet": ALIAS_WINDOW["packet"],
                     "rows": ALIAS_WINDOW["right"]})
        c("adopt", {"run": "batch", "block": "embed", "revision": 1,
                    "workers": ["w2", "w3"]})
        c("adopt", {"run": "batch", "block": "head", "revision": 1,
                    "workers": ["w2", "w3"]})
        inspected = c("inspect", {"run": "batch"})
        self.assertEqual(inspected["raw"], {"embed": 5, "head": 6})
        self.assertEqual(inspected["encodings"]["embed"]["slope"], 1)
        self.assertEqual(inspected["encodings"]["embed"]["intercept"], 4)
        basis = c("prepare", {"run": "batch"})
        self.assertEqual(basis["deltas"], {"embed": 5, "head": 6})
        receipt = c("apply", {"run": "batch", "block": "embed",
                             "basis": basis["stamp"], "request": "alias-embed"})
        self.assertEqual((receipt["delta"], receipt["weight"]), (5, 15))

        legacy_initial = legacy_earliest_summary(STEP, REVISION_WINDOW["initial"])
        legacy_right = legacy_earliest_summary(STEP, ALIAS_WINDOW["right"])
        self.assertEqual(
            legacy_initial,
            {"raw": {"embed": 6, "head": 9}, "factor": "2/3",
             "deltas": {"embed": 4, "head": 6}},
        )
        # The old workbench cannot distinguish the two materials at all.
        self.assertEqual(legacy_right, legacy_initial)


class HttpRevisionWindowTests(unittest.TestCase):
    def test_gate_is_exposed_over_http(self):
        with tempfile.TemporaryDirectory() as temp:
            db = Path(temp) / "http.sqlite"
            station = Station(db)
            server = CounterHTTP("127.0.0.1", 0, station)
            runner = Thread(target=server.serve_forever,
                            kwargs={"poll_interval": 0.02}, daemon=True)
            runner.start()
            root = f"http://127.0.0.1:{server.server_port}"
            try:
                def post(action, body):
                    request = Request(
                        f"{root}/actions/{action}",
                        data=json.dumps(body).encode("utf-8"),
                        headers={"Content-Type": "application/json"},
                        method="POST",
                    )
                    try:
                        with urlopen(request, timeout=5) as response:
                            return response.status, json.load(response)
                    except HTTPError as exc:
                        return exc.code, json.loads(exc.read().decode("utf-8"))

                with urlopen(root + "/healthz", timeout=5) as response:
                    self.assertTrue(json.load(response)["ready"])

                status, _ = post("declare", STEP)
                self.assertEqual(status, 200)
                post("submit", {"run": "batch", "packet": "initial",
                                "rows": REVISION_WINDOW["initial"]})
                post("adopt", {"run": "batch", "block": "embed", "revision": 1,
                               "workers": ["w2", "w3"]})
                post("adopt", {"run": "batch", "block": "head", "revision": 1,
                               "workers": ["w2", "w3"]})
                first = post("prepare", {"run": "batch"})[1]
                status, early = post("apply", {"run": "batch", "block": "embed",
                                               "basis": first["stamp"],
                                               "request": "http-early"})
                self.assertEqual(status, 200)
                self.assertEqual(early["weight"], 14)

                post("submit", {"run": "batch", "packet": "late",
                                "rows": REVISION_WINDOW["late"]})
                post("adopt", {"run": "batch", "block": "embed", "revision": 1,
                               "workers": ["w2", "w3", "w4"]})
                post("adopt", {"run": "batch", "block": "head", "revision": 2,
                               "workers": ["w2", "w3", "w4"]})
                basis = post("prepare", {"run": "batch"})[1]
                verdict_status, verdict = post("composition", {"run": "batch"})
                self.assertEqual(verdict_status, 200)
                self.assertFalse(verdict["compatible"])

                status, error = post("apply", {"run": "batch", "block": "head",
                                               "basis": basis["stamp"],
                                               "request": "http-head"})
                self.assertEqual(status, 409)
                self.assertEqual(error["error"], "basis-composition")
                self.assertEqual(error["conflicts"][0]["block"], "embed")

                state = post("state", {"run": "batch"})[1]
                self.assertEqual(state["weights"], {"embed": 14, "head": 20})
            finally:
                server.shutdown()
                runner.join()
                server.server_close()
                station.close()


class ReproductionScriptTests(unittest.TestCase):
    def test_script_reproduces_all_branches_against_disk(self):
        with tempfile.TemporaryDirectory() as temp:
            proc = subprocess.run(
                [sys.executable, str(SCRIPT), "--workdir", temp],
                cwd=str(REPO), capture_output=True, text=True, timeout=240,
            )
            self.assertEqual(
                proc.returncode, 0,
                msg=f"stdout:\n{proc.stdout}\nstderr:\n{proc.stderr}",
            )
            report = json.loads((Path(temp) / "report.json").read_text("utf-8"))
            self.assertTrue(report["all_ok"])
            self.assertEqual(set(report["cabinets"]),
                             {"wait", "first", "compatible", "alias"})
            self.assertTrue(all(
                cabinet["all_checks_passed"]
                for cabinet in report["cabinets"].values()
            ))
            self.assertEqual(
                report["cabinets"]["wait"]["facts"]["weights"],
                {"embed": 13, "head": 26},
            )
            first_facts = report["cabinets"]["first"]["facts"]
            self.assertEqual(first_facts["early_embed_weight"], 14)
            self.assertEqual(first_facts["final_state"]["weights"],
                             {"embed": 14, "head": 20})
            self.assertEqual(
                report["cabinets"]["compatible"]["facts"]["weights"],
                {"embed": 14, "head": 25},
            )
            self.assertEqual(
                report["cabinets"]["alias"]["facts"]["affine_fixed"][
                    "checkpoint_weights"],
                {"embed": 15, "head": 26},
            )
            for name in ("wait", "first", "compatible", "alias"):
                self.assertTrue((Path(temp) / f"{name}.sqlite").exists())


if __name__ == "__main__":
    unittest.main()
