from codesettle.workload import encoded

from tests import Training


class TestCommit(Training):
    def test_close_refuses_incomplete_install(self):
        basis = self.prepare()
        self.apply(basis, "head")
        self.fault("unfinished", "close", run="practice")
        self.assertEqual(self.call("close-status", run="practice")["missing"], ["embed"])

    def test_close_retry_preserves_checkpoint_and_receipts(self):
        expected = self.seal()
        self.assertEqual(expected, self.call("close", run="practice"))
        self.assertEqual(self.call("event-counts", run="practice")["counts"]["closed"], 1)
        proof = self.call("certificate", run="practice", block="head")
        self.assertEqual(proof["receipt"]["token"], expected["receipts"]["head"])
        self.assertTrue(self.call("reconcile", run="practice")["reconciled"])

    def test_fresh_revision_cannot_write_to_closed_checkpoint(self):
        self.seal()
        self.fault(
            "closed",
            "submit",
            run="practice",
            packet="after",
            rows=encoded("embed", 0, revision=2),
        )
        self.assertEqual(len(self.call("checkpoint", run="practice")["weights"]), 2)

    def test_summary_orders_fraction_numerically(self):
        self.seal(embed=4, head=-9)
        limits = self.call("checkpoint-range", run="practice")
        self.assertEqual((limits["minimum"], limits["maximum"]), (4, "38/3"))
        self.assertEqual(
            self.call("effective", run="practice")["deltas"], {"embed": "8/3", "head": -6}
        )

    def test_comparison_shows_signed_checkpoint_change(self):
        self.seal(run="practice", embed=4, head=6)
        self.seal(run="second", embed=-6, head=6)
        delta = self.call("checkpoint-diff", **{"from": "practice", "to": "second"})
        self.assertEqual(delta["moved"], {"embed": -10})

    def test_lineage_uses_frozen_parents(self):
        self.seal()
        plan = self.plan("child", parent="practice", base=None)
        self.call("declare", **plan)
        self.call(
            "submit",
            run="child",
            packet="zeros",
            rows=encoded("embed", 0) + encoded("head", 0),
        )
        for block in ("embed", "head"):
            self.call("adopt", run="child", block=block, revision=1, workers=["w1", "w2"])
        basis = self.call("prepare", run="child")
        self.apply(basis, "head", run="child")
        self.apply(basis, "embed", run="child")
        final = self.call("close", run="child")
        trace = self.call("lineage", run="child", limit=1)
        self.assertEqual(
            trace["ancestors"], [{"checkpoint": final["stamp"], "run": "child"}]
        )
        self.assertEqual(trace["next"], "practice")
