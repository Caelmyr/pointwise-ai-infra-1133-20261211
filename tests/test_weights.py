from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory

from codesettle.contracts import Fault
from codesettle.station import Station
from codesettle.workload import encoded

from tests import Training


class TestWeights(Training):
    def test_first_install_stores_fraction_and_origin(self):
        basis = self.prepare(embed=4, head=9)
        row = self.apply(basis, "embed")
        self.assertEqual((row["delta"], row["weight"]), ("8/3", "38/3"))
        self.assertEqual(
            self.call("installation-origin", run="practice", block="embed")["revision"], 1
        )
        self.assertEqual(self.call("applied-totals", run="practice")["change"], "8/3")

    def test_reordered_attempt_for_same_block_does_not_duplicate(self):
        basis = self.prepare()
        first = self.apply(basis, "embed")
        self.assertEqual(self.apply(basis, "embed"), first)
        self.fault(
            "installed",
            "apply",
            run="practice",
            block="embed",
            basis=basis["stamp"],
            request="also",
        )
        self.assertEqual(self.call("state", run="practice")["installed"], ["embed"])

    def test_stale_unexecuted_basis_cannot_be_applied(self):
        early = self.prepare()
        self.submit("edit", encoded("head", 4, revision=2))
        self.activate("head", 2)
        self.fault(
            "stale-basis",
            "apply",
            run="practice",
            block="embed",
            basis=early["stamp"],
            request="late",
        )
        self.assertEqual(
            self.call("state", run="practice")["weights"], {"embed": 10, "head": 10}
        )

    def test_id_cannot_be_moved_between_blocks(self):
        basis = self.prepare()
        self.apply(basis, "embed", "fixed")
        self.fault(
            "apply-id-changed",
            "apply",
            run="practice",
            block="head",
            basis=basis["stamp"],
            request="fixed",
        )
        self.assertIsNone(
            self.call("block-state", run="practice", block="head")["receipt"]
        )

    def test_receipt_page_can_resume_at_end(self):
        self.seal()
        first = self.call("receipt-page", run="practice", offset=0, limit=1)
        final = self.call("receipt-page", run="practice", offset=first["next"], limit=2)
        self.assertEqual(first["receipts"][0]["block"], "embed")
        self.assertTrue(final["complete"])
        self.assertEqual(final["receipts"][0]["block"], "head")

    def test_competing_requests_only_install_once_on_disk(self):
        with TemporaryDirectory() as temp:
            file = Path(temp) / "weights.sqlite"
            disk = Station(file)
            original = self.station
            self.station = disk
            basis = self.prepare()
            self.station = original

            def attempt(name):
                try:
                    return disk.dispatch(
                        "apply",
                        {
                            "run": "practice",
                            "block": "embed",
                            "basis": basis["stamp"],
                            "request": name,
                        },
                    )["request"]
                except Fault as exc:
                    return exc.code

            with ThreadPoolExecutor(max_workers=2) as pool:
                outcomes = list(pool.map(attempt, ("t1", "t2")))
            self.assertEqual(outcomes.count("installed"), 1)
            self.assertEqual(
                disk.dispatch("state", {"run": "practice"})["installed"], ["embed"]
            )
            disk.close()
