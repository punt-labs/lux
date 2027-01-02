"""Display-owned consent records, including withdrawals, for one layout."""

from __future__ import annotations

import json
from contextlib import suppress
from typing import TYPE_CHECKING, Self, final

from punt_lux.display.settings.private_file import PrivateFile
from punt_lux.wire.mesh.roster import MeshFields, MeshRoster
from punt_lux.wire.model.messages.connect_message import MeshDeclaration

if TYPE_CHECKING:
    from pathlib import Path

__all__ = ["MeshMembership"]


@final
class MeshMembership:
    """The last choice of every store; the Display serializes all changes."""

    _file: PrivateFile
    _roster: MeshRoster
    _choices: dict[str, MeshDeclaration]
    __slots__ = ("_choices", "_file", "_roster")

    def __new__(cls, directory: Path, layout_id: str) -> Self:
        self = super().__new__(cls)
        self._roster = MeshRoster(layout_id, 0, ())
        self._file = PrivateFile(directory / f"roster-{layout_id}.json")
        self._choices = {}
        with suppress(FileNotFoundError):
            self._restore(json.loads(self._file.text()))
        return self

    @property
    def revision(self) -> int:
        """Return the last durably committed version."""
        return self._roster.revision

    def consents(self, choice: MeshDeclaration) -> bool:
        """Return whether this exact consent is still current."""
        return (
            choice.action == "join"
            and self._choices.get(choice.peer.instance_id) == choice
        )

    def _restore(self, raw: object) -> None:
        match MeshFields.mapping(raw, 3):
            case {
                "layout_id": str(layout),
                "revision": int(revision),
                "choices": records,
            } if layout == self._roster.layout_id:
                for record in MeshFields.items(records):
                    choice = MeshDeclaration.from_dict(record)
                    if (
                        choice.layout_id != layout
                        or choice.peer.instance_id in self._choices
                    ):
                        raise ValueError("inconsistent stored consent")
                    self._choices[choice.peer.instance_id] = choice
                self._roster = self._snapshot(revision, self._choices)
            case _:
                raise ValueError("invalid membership file")

    def _snapshot(
        self, revision: int, choices: dict[str, MeshDeclaration]
    ) -> MeshRoster:
        peers = tuple(c.peer for c in choices.values() if c.action == "join")
        return MeshRoster(self._roster.layout_id, revision, peers)

    def _validate(self, choice: MeshDeclaration) -> None:
        if choice.layout_id != self._roster.layout_id:
            raise ValueError("wrong mesh layout")
        previous = self._choices.get(choice.peer.instance_id)
        if previous is None or previous == choice:
            return
        if previous.peer.hostname != choice.peer.hostname:
            raise ValueError("store pinned to another host")
        if choice.generation <= previous.generation:
            raise ValueError("stale or conflicting consent")

    def apply(self, choice: MeshDeclaration) -> MeshRoster:
        """Commit revision and pinned consent together before introducing peers."""
        self._validate(choice)
        key = choice.peer.instance_id
        if self._choices.get(key) == choice:
            return self._roster
        choices = {**self._choices, key: choice}
        roster = self._snapshot(self.revision + 1, choices)
        self._file.replace(
            json.dumps(
                {
                    "layout_id": roster.layout_id,
                    "revision": roster.revision,
                    "choices": [c.to_dict() for c in choices.values()],
                }
            )
        )
        self._choices = choices
        self._roster = roster
        return roster
