from random import Random

from codesettle.station import Station
from codesettle.workload import encoded, stage

from tests import Training


class TestReduce(Training):
    def test_native_step_factor_is_signed_and_exact(self):
        basis = self.prepare(embed=4, head=-9)
        self.assertEqual(basis["raw"], {"embed": 4, "head": -9})
        self.assertEqual(basis["factor"], "2/3")
        self.assertEqual(basis["deltas"], {"embed": "8/3", "head": -6})

    def test_zero_vector_keeps_unit_factor(self):
        basis = self.prepare(embed=0, head=0)
        self.assertEqual(basis["factor"], 1)
        self.assertEqual(
            self.call("intensity", run="practice")["polarity"]["zero"], ["embed", "head"]
        )

    def test_both_signed_maxima_are_reported(self):
        self.prepare(embed=32768, head=-32768)
        maxima = self.call("intensity", run="practice")
        self.assertEqual(maxima["peak_blocks"], ["embed", "head"])
        self.assertEqual(maxima["peak"], 32768)

    def test_identical_prepare_does_not_append_event(self):
        first = self.prepare()
        self.assertEqual(self.call("prepare", run="practice"), first)
        self.assertEqual(
            self.call("event-counts", run="practice")["counts"]["prepared"], 1
        )

    def test_equivalent_repacking_has_same_basis(self):
        data = encoded("embed", 6) + encoded("head", 20)
        first = stage(self.station, self.plan(), data[:], 99)
        other = Station(":memory:")
        self.addCleanup(other.close)
        Random(413).shuffle(data)
        self.assertEqual(stage(other, self.plan(), data + data[:1], 1), first)

    def test_difference_separates_changes_to_evidence_and_numbers(self):
        before = self.prepare()
        same_value = encoded("embed", 4, revision=2, slope=12)
        self.submit("correction", same_value)
        self.activate("embed", 2)
        change = self.call("difference", run="practice", stamp=before["stamp"])["changed"]
        self.assertEqual(
            change,
            {
                "effective": [],
                "evidence": ["embed"],
                "factor_changed": False,
                "reconstructed": [],
            },
        )

    def test_paged_material_uses_one_step_basis(self):
        basis = self.prepare(embed=-7, head=2)
        first = self.call("rows", run="practice", offset=0, limit=1)
        second = self.call("rows", run="practice", offset=1, limit=1)
        self.assertEqual(first["basis"], second["basis"])
        self.assertEqual(first["rows"][0]["delta"], -6)
        self.assertTrue(second["complete"])
        total = self.call("contribution-total", run="practice", blocks=["head", "head"])
        self.assertEqual(total["effective_total"], basis["deltas"]["head"])
