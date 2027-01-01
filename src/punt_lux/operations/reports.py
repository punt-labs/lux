"""Install passive publications without registering a publisher or an event leg."""

from __future__ import annotations

import json
import time
from dataclasses import dataclass
from typing import TYPE_CHECKING

from punt_lux.hub.passive_body import PassiveBody
from punt_lux.hub.publications import Publications
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.kernel.hub_paths import HubPaths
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

    def publish(self, raw: object) -> dict[str, str]:
        """Serialize a new submission or replacement against user close and expiry."""
        store = Publications(HubPaths().dir, renewable=self.display.frames.renewable)
        with self.display.write_lock():
            self.display.frames.bind_revocation(store.revoke)
            return store.publish(raw, self._validate, self._install)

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
        )
        self.display.show_scene(
            _SOURCE,
            scene,
            roots,
            presentation,
            ttl_seconds=report.remaining(time.time()),
        )
        self.marks.mark_dirty(scene)
