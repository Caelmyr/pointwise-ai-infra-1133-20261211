from codesettle.adoption import service as adoption
from codesettle.commit import service as commit
from codesettle.contracts import Fault
from codesettle.layout import service as layout
from codesettle.logbook import service as logbook
from codesettle.logbook.store import Shelf
from codesettle.reduce import service as reduce
from codesettle.weights import service as weights
from codesettle.wire import service as wire

ACTIONS = {
    fn.__name__.replace("_", "-"): fn
    for fn in (
        layout.declare,
        layout.describe,
        layout.topology,
        layout.plans,
        layout.origin,
        layout.compare_layout,
        layout.base_slice,
        wire.submit,
        wire.shares,
        wire.parcel,
        wire.missing,
        wire.shipment,
        wire.census,
        adoption.adopt,
        adoption.scope,
        adoption.history,
        adoption.source,
        adoption.change,
        adoption.witness_coverage,
        reduce.inspect,
        reduce.prepare,
        reduce.saved,
        reduce.difference,
        reduce.details,
        reduce.rows,
        reduce.intensity,
        reduce.contribution_total,
        weights.apply,
        weights.receipt_lookup,
        weights.state,
        weights.block_state,
        weights.applied_totals,
        weights.applied_bases,
        weights.receipt_page,
        weights.installation_origin,
        weights.composition,
        commit.close,
        commit.checkpoint,
        commit.effective,
        commit.certificate,
        commit.checkpoint_diff,
        commit.lineage,
        logbook.timeline,
        logbook.inventory,
        logbook.event_counts,
        commit.checkpoint_slice,
        commit.checkpoint_range,
        commit.reconcile,
        commit.close_status,
    )
}
WRITE_ACTIONS = frozenset("declare submit adopt prepare apply close".split())


class Station:
    def __init__(self, path):
        self.shelf = Shelf(path)

    def dispatch(self, action, body):
        if action not in ACTIONS:
            raise Fault("no-action", "Unknown station action", 404)
        with self.shelf.session(action in WRITE_ACTIONS) as tx:
            return ACTIONS[action](tx, body)

    def close(self):
        self.shelf.close()
