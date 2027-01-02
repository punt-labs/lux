"""Install passive publications without registering a publisher or an event leg."""

from __future__ import annotations

import json
import time
from contextlib import ExitStack
from copy import deepcopy
from dataclasses import dataclass
from typing import TYPE_CHECKING

from punt_lux.hub.passive_body import PassiveBody
from punt_lux.hub.publications import Publications
from punt_lux.hub.room_writer import RoomWriter
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.kernel.hub_paths import HubPaths
from punt_lux.kernel.local_host import LocalHost
from punt_lux.wire.model.frame_provenance import FrameProvenance
from punt_lux.wire.model.ids import SceneId
from punt_lux.wire.model.scene_presentation import ScenePresentation
from punt_lux.wire.model.scope import Scope
from punt_lux.wire.model.submission_gate import SubmissionGate
from punt_lux.wire.operations.common import OpError

if TYPE_CHECKING:
    from collections.abc import Sequence

    from punt_lux.hub.hub_display import HubDisplay
    from punt_lux.hub.publications import Report
    from punt_lux.operations.ports import DirtyMarker
    from punt_lux.operations.wire_tree import WireTreeDecoder
    from punt_lux.wire.model.element import Element

_SOURCE = Scope.on_behalf_of(ConnectionId("\x1fpassive"))


@dataclass(frozen=True, slots=True)
class ReportOperations:
    """Project the durable database into the Hub under its ordinary write lock."""

    display: HubDisplay
    decoder: WireTreeDecoder
    marks: DirtyMarker

    def restore(self) -> None:
        """Restore before accepting requests; startup never gives a new TTL."""
        paths = HubPaths()
        paths.prepare()
        store = Publications(paths.dir)
        with self.display.write_lock():
            self.display.frames.bind_revocation(store.revoke)
            for report in store.live():
                self._install(report)

    @staticmethod
    def _origin(raw: object, publisher: Scope | None) -> FrameProvenance:
        """Use only server-observed facts. Refresh needs no process lookup."""
        author = (
            RoomWriter.identify(publisher)
            if publisher and isinstance(raw, dict) and "request" in raw
            else None
        )
        return FrameProvenance(
            host=LocalHost.name(), client=author or "unidentified", passive=True
        )

    def publish(self, raw: object, *, publisher: Scope | None = None) -> dict[str, str]:
        """Serialize a new submission or replacement against user close and expiry."""
        # Resolve the accepted socket outside the store lock.
        source = self._origin(raw, publisher)
        store = Publications(
            HubPaths().dir, renewable=self.display.frames.renewable, publisher=source
        )
        with self.display.write_lock(), ExitStack() as rollback:
            self.display.frames.bind_revocation(store.revoke)
            receipt = store.publish(
                raw,
                self._validate,
                lambda report: self._stage(report, rollback),
                before_submit=self._reclaim_capacity,
            )
            rollback.pop_all()
            return receipt

    def _reclaim_capacity(self) -> None:
        # A monotonic expiry can precede the wall deadline. Retry due
        # cleanup before opening the write transaction: revoke needs its own.
        for scene in self.display.frames.expire_due():
            self.marks.mark_dirty(scene)

    def _stage(self, report: Report, rollback: ExitStack) -> None:
        # Eviction marks the old roots removed, so retain independent copies.
        # Replication queues IDs and reads the scene only after this lock releases.
        scene = SceneId(report.frame)
        previous = deepcopy(self.display.scene_roots(scene))
        self.display.frames.checkpoint_report(scene, rollback)
        rollback.callback(self.display.replace_scene, _SOURCE, scene, previous)
        self._install(report)

    def _validate(self, body: PassiveBody) -> None:
        self._decode(body)

    def _decode(self, body: PassiveBody) -> Sequence[Element]:
        roots = self.decoder.decode(json.loads(body.json), _SOURCE.connection_id)
        if isinstance(roots, OpError):
            raise ValueError("Invalid report")
        if SubmissionGate().first_rejection(SceneId("report"), roots):
            raise ValueError("Invalid report")
        self.display.write_seam.require_within_cap(roots)
        return roots

    def _install(self, report: Report) -> None:
        roots = self._decode(PassiveBody.parse(json.loads(report.body)))
        scene = SceneId(report.frame)
        presentation = ScenePresentation(
            report.frame,
            title=report.name,
            frame_title=f"{report.name} · Passive publication",
            provenance=report.provenance,
        )
        self.display.show_scene(
            _SOURCE,
            scene,
            roots,
            presentation,
            ttl_seconds=report.remaining(time.time()),
        )
        self.marks.mark_dirty(scene)
