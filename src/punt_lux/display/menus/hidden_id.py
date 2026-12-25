"""The one ImGui label and ID guard: compose a guarded ``label##salt``.

ImGui separates a widget's visible label from its hidden id with ``##``, and a
``###`` resets the id -- so a raw ``#`` in a label or in any salt component can
forge that syntax and collide two ids. This type owns the single guard, a
zero-width space after every ``#``, so menus, frame titles and scene titles do
not write the escape themselves: :meth:`compose` builds a guarded id from a
visible label and its salt. It guards every part of the id, not just the visible
label, because a ``#`` in any part can forge the syntax. With ``##`` ImGui hashes
the label too, so a new label is a new widget; :meth:`compose_renamable` uses
``###``, which leaves the text out of the hash.
"""

from __future__ import annotations

from typing import ClassVar, final

__all__ = ["MenuHiddenId"]


@final
class MenuHiddenId:
    """Guard the labels and IDs of menus, frame titles and scene titles."""

    # ImGui's separator between a widget's visible label and its hidden id.
    _SALT: ClassVar[str] = "##"
    # As ``_SALT``, but ImGui hashes only what follows it.
    _RESET: ClassVar[str] = "###"
    # A zero-width space; placed after each ``#`` so a component's ``#`` cannot
    # forge the ``##``/``###`` heading syntax ImGui parses.
    _ZWSP: ClassVar[str] = chr(0x200B)

    __slots__ = ()

    @classmethod
    def compose(cls, label: str, *salt: str) -> str:
        """Compose a guarded id: ``label##salt`` with every ``#`` neutralised.

        Every component -- the visible label AND each ``:``-joined salt part (hub
        token, owner, item or frame id) -- is guarded, so a ``#`` anywhere cannot
        forge the id syntax and collide two lines that read the same.
        """
        guarded = [cls._guard(component) for component in (label, *salt)]
        return f"{guarded[0]}{cls._SALT}{':'.join(guarded[1:])}"

    @classmethod
    def compose_renamable(cls, text: str, stable_id: str) -> str:
        """Compose a label whose ``text`` may change without changing its ID.

        ImGui hashes ``stable_id`` alone, so it must be unique in its ID scope. A
        window keeps its place, and a tab or section its state, under a new
        ``text``.
        """
        return f"{cls._guard(text)}{cls._RESET}{cls._guard(stable_id)}"

    @classmethod
    def _guard(cls, component: str) -> str:
        """Neutralise every ``#`` in one component so it cannot forge the salt."""
        return component.replace("#", f"#{cls._ZWSP}")
