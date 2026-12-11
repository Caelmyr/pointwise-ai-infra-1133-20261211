from tests import Training


class TestLayout(Training):
    def test_declare_is_unaffected_by_wire_order(self):
        body = self.plan()
        first = self.call("declare", **body)
        second = self.call(
            "declare",
            **dict(body, workers=body["workers"][::-1], blocks=body["blocks"][::-1]),
        )
        self.assertEqual(first, second)
        self.assertEqual(self.call("event-counts", run="practice")["total"], 1)

    def test_duplicate_coordinate_is_rejected(self):
        bad = [{"worker": "w1", "x": 2}, {"worker": "w2", "x": 2}]
        self.fault("workers", "declare", **self.plan(workers=bad))
        self.assertEqual(self.call("plans", after="", limit=1)["plans"], [])

    def test_no_silent_change_to_limit(self):
        self.call("declare", **self.plan())
        self.fault("plan-changed", "declare", **self.plan(cap=7))
        looked_up = self.call("describe", run="practice")
        self.assertEqual(looked_up["manifest"]["cap"], 6)
        self.assertFalse(looked_up["closed"])

    def test_successor_uses_exact_checkpoint_weights(self):
        expected = self.seal(embed=4, head=-9)
        child = self.call("declare", **self.plan("next", parent="practice", base=None))
        self.assertEqual(child["base"], expected["weights"])
        self.assertEqual(self.call("origin", run="next")["weight_range"], [4, "38/3"])

    def test_cannot_create_successor_from_unclosed_step(self):
        self.call("declare", **self.plan())
        self.fault(
            "no-checkpoint", "declare", **self.plan("next", parent="practice", base=None)
        )

    def test_page_preserves_sorted_names_and_exact_bounds(self):
        self.call("declare", **self.plan())
        first = self.call("base-slice", run="practice", offset=0, limit=1)
        second = self.call("base-slice", run="practice", offset=first["next"], limit=1)
        self.assertEqual(list(first["weights"]), ["embed"])
        self.assertEqual(list(second["weights"]), ["head"])
        self.assertTrue(second["complete"])

    def test_layout_comparison_reports_worker_moved(self):
        workers = [{"worker": "w1", "x": 4}, {"worker": "new", "x": 5}]
        self.call("declare", **self.plan())
        self.call("declare", **self.plan("other", workers=workers))
        comparison = self.call("compare-layout", **{"from": "practice", "to": "other"})
        self.assertEqual(comparison["moved_workers"], {"w1": [1, 4]})
        self.assertEqual(comparison["added_workers"], ["new"])
