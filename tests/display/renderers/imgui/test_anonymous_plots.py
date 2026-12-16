"""AnonymousPlots gives each id-less plot a key and a memory for one arrival."""

from __future__ import annotations

from typing import TYPE_CHECKING

from punt_lux.display.renderers.imgui.anonymous_plots import AnonymousPlots
from punt_lux.wire.model import SceneMessage
from punt_lux.wire.model.elements import PlotElement, TextElement

if TYPE_CHECKING:
    from punt_lux.wire.model.elements import Element

_SLOT = "slot"


def _scene(*elements: Element, scene_id: str = "s1") -> SceneMessage:
    return SceneMessage(id=scene_id, elements=list(elements), frame_id=scene_id)


class TestKeys:
    def test_two_plots_in_one_scene_get_different_keys(self) -> None:
        first, second = PlotElement(id=""), PlotElement(id="")
        anon = AnonymousPlots()
        anon.arrive(_scene(first, second))
        assert anon.of(first).key != anon.of(second).key

    def test_the_same_plot_object_arriving_again_gets_a_new_key(self) -> None:
        # CPython reuses addresses: a later push can hold a plot at the same
        # id() as an earlier one, and ImPlot must not take it for the old plot.
        plot = PlotElement(id="")
        anon = AnonymousPlots()
        anon.arrive(_scene(plot))
        first = anon.of(plot).key
        anon.arrive(_scene(plot))
        assert anon.of(plot).key != first

    def test_a_key_is_never_reused_across_scenes(self) -> None:
        a, b = PlotElement(id=""), PlotElement(id="")
        anon = AnonymousPlots()
        anon.arrive(_scene(a, scene_id="s1"))
        anon.arrive(_scene(b, scene_id="s2"))
        assert anon.of(a).key != anon.of(b).key

    def test_a_plot_inside_a_group_is_found_by_its_path(self) -> None:
        plot = PlotElement(id="")
        anon = AnonymousPlots()
        anon.arrive(_scene(TextElement(id="t", content="x"), plot))
        assert anon.of(plot).key.endswith("-1")


class TestMemory:
    def test_a_plot_remembers_within_an_arrival(self) -> None:
        plot = PlotElement(id="")
        anon = AnonymousPlots()
        anon.arrive(_scene(plot))
        anon.of(plot).state.set(_SLOT, 3)
        assert anon.of(plot).state.get(_SLOT) == 3

    def test_a_new_arrival_of_the_scene_forgets_it(self) -> None:
        plot = PlotElement(id="")
        anon = AnonymousPlots()
        anon.arrive(_scene(plot))
        anon.of(plot).state.set(_SLOT, 3)
        anon.arrive(_scene(plot))
        assert anon.of(plot).state.get(_SLOT) is None

    def test_another_scenes_arrival_keeps_it(self) -> None:
        plot = PlotElement(id="")
        anon = AnonymousPlots()
        anon.arrive(_scene(plot, scene_id="s1"))
        anon.of(plot).state.set(_SLOT, 3)
        anon.arrive(_scene(PlotElement(id=""), scene_id="s2"))
        assert anon.of(plot).state.get(_SLOT) == 3

    def test_a_plot_that_never_arrived_has_no_memory(self) -> None:
        plot = PlotElement(id="")
        anon = AnonymousPlots()
        anon.of(plot).state.set(_SLOT, 3)
        assert anon.of(plot).state.get(_SLOT) is None
