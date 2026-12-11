from codesettle.workload import encoded

from tests import Training


class TestWire(Training):
    def setUp(self):
        super().setUp()
        self.call("declare", **self.plan())

    def test_exact_overlap_counts_once(self):
        rows = encoded("embed", 4)
        first = self.submit("first", rows)
        self.assertEqual(self.submit("first", rows[::-1] + rows[:1]), first)
        second = self.submit("second", rows[:2])
        self.assertEqual(second["admitted"], [])
        self.assertEqual(
            self.call("shipment", run="practice", packet="second")["repeated"], 2
        )

    def test_conflict_rolls_back_other_coordinate(self):
        self.submit("first", encoded("head", 6, xs=(2,)))
        conflicting = encoded("embed", 4, xs=(1,)) + encoded("head", 5, xs=(2,))
        self.fault("share-clash", "submit", run="practice", packet="bad", rows=conflicting)
        self.assertEqual(
            self.call("census", run="practice", revision=1)["by_block"],
            {"embed": 0, "head": 1},
        )
        self.fault("no-packet", "parcel", run="practice", packet="bad")

    def test_packet_id_bound_to_canonical_contents(self):
        self.submit("same", encoded("embed", 2))
        self.fault(
            "packet-changed",
            "submit",
            run="practice",
            packet="same",
            rows=encoded("embed", 3),
        )

    def test_reports_exact_missing_coordinates(self):
        self.submit("first", encoded("embed", 4, xs=(2,)))
        result = self.call(
            "missing",
            run="practice",
            workers=["w1", "w2", "w2"],
            blocks=["embed"],
            revision=1,
        )
        self.assertEqual(result["checked"], 2)
        self.assertEqual(result["missing"], [{"block": "embed", "worker": "w1", "x": 1}])

    def test_rejects_foreign_worker_before_writing(self):
        self.fault(
            "worker",
            "submit",
            run="practice",
            packet="bad",
            rows=encoded("embed", 4, xs=(5,)),
        )
        shares = self.call("shares", run="practice", block="embed", revision=1)
        self.assertEqual(shares["waiting"], ["w1", "w2", "w3", "w4"])

    def test_distinguishes_revision_at_same_coordinate(self):
        rows = encoded("embed", 2, revision=1) + encoded("embed", -2, revision=2)
        self.submit("combined", rows)
        revision = self.call("shares", run="practice", block="embed", revision=2)
        self.assertEqual(revision["shares"][0]["value"], 65535)
        self.assertTrue(all(row["revision"] == 2 for row in revision["shares"]))

    def test_disallows_boolean_residue(self):
        rows = encoded("embed", 2)
        rows[0]["value"] = True
        self.fault("integer", "submit", run="practice", packet="strict", rows=rows)
