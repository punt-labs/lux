"""ProjectTitles: the title each listed project shows, fixed while it is listed."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

from punt_lux.display.menus.distinct_text import DistinctText

if TYPE_CHECKING:
    from punt_lux.display.menus.project_ref import ProjectGroup

__all__ = ["ProjectTitles"]

# A project's machine and its name before any number.
type _Declared = tuple[str, str]


@final
class ProjectTitles:
    """Gives a project its title when it is first listed, and never changes it.

    A project is told apart from the others by its declared identity, never by
    the text it shows. When it first appears it takes its name, led by its machine
    once more than one machine is listed, and the lowest number that makes it read
    unlike every title held on screen. From then on its title is the same text
    for as long as it stays listed, whatever Hub, machine or relay of it comes or
    goes, and whatever any Hub later says its name is. A project that leaves and
    returns is a newcomer again.
    """

    _held: dict[ProjectGroup, str]
    __slots__ = ("_held",)

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._held = {}
        return self

    def refresh(self, listed: dict[ProjectGroup, _Declared]) -> dict[ProjectGroup, str]:
        """Return every listed project's title, giving each newcomer its own.

        *listed* maps each project to its machine and name, oldest first.
        """
        held = {key: title for key, title in self._held.items() if key in listed}
        names = self._requests(listed, held)
        text = DistinctText(names.values())
        for title in held.values():
            text.hold(title)
        for key, name in names.items():
            held[key] = DistinctText.shown(name, text.take(name))
        self._held = held
        return held

    @staticmethod
    def _requests(
        listed: dict[ProjectGroup, _Declared], held: dict[ProjectGroup, str]
    ) -> dict[ProjectGroup, str]:
        """Return what each newcomer asks to be called, led by its machine if named."""
        named = len({host for host, _ in listed.values()} - {""}) > 1
        return {
            key: ProjectTitles._name(host if named else "", base)
            for key, (host, base) in listed.items()
            if key not in held
        }

    @staticmethod
    def _name(host: str, base: str) -> str:
        """Return a machine's lead on a project name, when it has one."""
        return f"{host} :: {base}" if host else base
