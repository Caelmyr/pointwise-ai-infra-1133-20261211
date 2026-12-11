from codesettle.workload import encoded

from tests import Training


class TestAdoption(Training):
    def setUp(self):
        super().setUp()
        self.call("declare", **self.plan())
        self.submit("first", encoded("embed", 4, xs=(1, 2, 3, 4)))
        self.submit("second", encoded("embed", 8, revision=2, xs=(1, 2, 3, 4)))

    def test_arrival_by_itself_does_not_activate(self):
        self.assertEqual(self.call("scope", run="practice")["pending"], ["embed", "head"])
        self.fault("pending-blocks", "prepare", run="practice")

    def test_current_revision_may_gain_but_not_lose_witnesses(self):
        first = self.activate("embed", 1)
        expanded = self.activate("embed", 1, ("w3", "w2", "w1"))
        self.assertNotEqual(expanded["stamp"], first["stamp"])
        self.fault(
            "lost-witness",
            "adopt",
            run="practice",
            block="embed",
            revision=1,
            workers=["w1", "w3"],
        )
        report = self.call("witness-coverage", run="practice")
        self.assertTrue(report["cards"][0]["has_primary"])
        self.assertEqual(report["minimum_selected"], 3)

    def test_exact_adoption_retry_is_order_invariant(self):
        first = self.activate("embed", 1)
        again = self.activate("embed", 1, ("w2", "w1"))
        self.assertEqual(again, first)
        self.assertEqual(self.call("event-counts", run="practice")["counts"]["adopted"], 1)

    def test_rollback_revision_does_not_change_active_card(self):
        self.activate("embed", 1)
        latest = self.activate("embed", 2, ("w3", "w4"))
        self.fault(
            "old-revision",
            "adopt",
            run="practice",
            block="embed",
            revision=1,
            workers=["w1", "w2"],
        )
        self.assertEqual(
            self.call("scope", run="practice")["current"][0]["stamp"], latest["stamp"]
        )

    def test_history_separates_active_card_from_prior_provenance(self):
        early = self.activate("embed", 1)
        self.activate("embed", 2, ("w2", "w4"))
        old = self.call("source", run="practice", block="embed", stamp=early["stamp"])
        delta = self.call("change", run="practice", block="embed", stamp=early["stamp"])
        self.assertEqual(old["revision"], 1)
        self.assertEqual(
            (delta["added"], delta["removed"], delta["changed"]), (["w4"], ["w1"], ["w2"])
        )

    def test_history_cursor_stops_on_last_visible_record(self):
        self.activate("embed", 1)
        self.activate("embed", 2)
        first = self.call("history", run="practice", block="embed", after=0, limit=1)
        self.assertEqual(first["history"][0]["detail"]["revision"], 1)
        second = self.call(
            "history", run="practice", block="embed", after=first["after"], limit=2
        )
        self.assertEqual(second["history"][0]["detail"]["revision"], 2)

    def test_missing_witness_does_not_stage_incomplete_revision(self):
        self.fault(
            "no-share",
            "adopt",
            run="practice",
            block="embed",
            revision=3,
            workers=["w1", "w2"],
        )
        self.assertEqual(self.call("scope", run="practice")["current"], [])
