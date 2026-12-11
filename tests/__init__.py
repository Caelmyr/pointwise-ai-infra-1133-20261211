from unittest import TestCase

from codesettle.contracts import Fault
from codesettle.station import Station
from codesettle.workload import demo_plan, encoded, stage


class Training(TestCase):
    def setUp(self):
        self.station = Station(":memory:")
        self.addCleanup(self.station.close)

    def call(self, action, **body):
        return self.station.dispatch(action, body)

    def fault(self, code, action, **body):
        with self.assertRaises(Fault) as caught:
            self.call(action, **body)
        self.assertEqual(caught.exception.code, code)

    def plan(self, run="practice", **options):
        return dict(demo_plan(run), **options)

    def prepare(self, run="practice", embed=4, head=6):
        rows = encoded("embed", embed) + encoded("head", head)
        return stage(self.station, self.plan(run), rows, 3)

    def apply(self, basis, block, request=None, run="practice"):
        return self.call(
            "apply",
            run=run,
            block=block,
            basis=basis["stamp"],
            request=request or f"take-{block}",
        )

    def seal(self, run="practice", embed=4, head=6):
        plan = self.prepare(run=run, embed=embed, head=head)
        for block in ("embed", "head"):
            self.apply(plan, block, run=run)
        return self.call("close", run=run)

    def submit(self, packet, rows):
        return self.call("submit", run="practice", packet=packet, rows=rows)

    def activate(self, block, revision, workers=("w1", "w2")):
        return self.call(
            "adopt", run="practice", block=block, revision=revision, workers=list(workers)
        )
