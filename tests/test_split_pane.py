"""The draggable grid/detail split: ratio store, render order, and geometry.

Headless coverage for the two-pane split. The store owns the Display-local
divider ratio in per-scene ``WidgetState`` — clamped, isolated per scene, and
durable across a re-push. ``SplitPaneElement`` drives a ``SplitPaneRenderer`` in
top → divider → bottom order and rejects a plain renderer. A geometry double
proves the fixed relationship the real ImGui splitter must keep: the grid rect
sits above the divider, which sits above the detail rect, with no overlap.

Two guards close the ImGui-boundary gaps the rest of the file's Python doubles
leave open. ``TestSplitterSignature`` replays ``ImGuiSplitPaneRenderer`` itself
against the *installed* ``imgui.internal.splitter_behavior`` binding — the call
site's positional order and its 3-tuple unpack must bind to the real signature,
so a binding upgrade or a call-site edit fails a test, not the live display.
``TestFactoryDispatch`` proves a real ``ImGuiRendererFactory`` resolves the split
to its own renderer, not to the ``GroupElement`` entry it also matches. The live
drag itself is a Level-6 visual check.
"""

from __future__ import annotations

import math
from typing import TYPE_CHECKING, Self, cast
from unittest.mock import MagicMock

import pytest
from imgui_bundle import imgui

from punt_lux.display.markdown_host import MarkdownHost
from punt_lux.display.renderers.imgui.factory import ImGuiRendererFactory
from punt_lux.display.renderers.imgui.split_pane import ImGuiSplitPaneRenderer
from punt_lux.display.renderers.imgui.split_ratio_store import SplitRatioStore
from punt_lux.display.replica.popup_ledger import PopupLedger
from punt_lux.display.replica.table_states import TableStates
from punt_lux.display.replica.widget_state import WidgetState
from punt_lux.display.settings.split_positions import SplitPositions
from punt_lux.wire.model.element_factory import JsonElementFactory
from punt_lux.wire.model.elements.split_pane import SplitPaneElement, SplitPaneRenderer
from punt_lux.wire.model.elements.text import TextElement
from punt_lux.wire.model.renderer import Renderer

if TYPE_CHECKING:
    from punt_lux.display.texture_cache import TextureCache

# -- builders ---------------------------------------------------------------


def _split(default_ratio: float = 0.6) -> SplitPaneElement:
    """Build a split pane over two text panes."""
    return SplitPaneElement(
        id="sp",
        top=TextElement(id="grid", content="grid"),
        bottom=TextElement(id="detail", content="detail"),
        default_ratio=default_ratio,
    )


def _store(
    state: WidgetState,
    element_id: str = "sp",
    positions: SplitPositions | None = None,
) -> SplitRatioStore:
    """Build one split's ratio store over ``state``."""
    return SplitRatioStore(state, element_id, positions, "s")


# -- the ratio store --------------------------------------------------------


class TestSplitRatioStore:
    def test_absent_ratio_returns_the_default(self) -> None:
        store = _store(WidgetState(TableStates()))
        assert store.ratio(0.55) == 0.55

    def test_stored_ratio_survives_a_reread(self) -> None:
        state = WidgetState(TableStates())
        _store(state).set_ratio(0.42)
        # A fresh store over the SAME scene state reads the persisted value: a
        # re-push rebuilds the arbiter but keeps the WidgetState, so the drag holds.
        assert _store(state).ratio(0.6) == pytest.approx(0.42)

    def test_ratio_is_clamped_only_off_the_degenerate_edges(self) -> None:
        # The store's job is to reject 0/1 garbage, not impose layout policy; the
        # renderer's per-frame pixel floors are the real clamp. So the band is
        # degenerate: 1.0 -> 0.99, 0.0 -> 0.01, and everything strictly between is
        # left untouched.
        store = _store(WidgetState(TableStates()))
        store.set_ratio(1.0)
        assert store.ratio(0.6) == 0.99  # capped off the top edge
        store.set_ratio(0.0)
        assert store.ratio(0.6) == 0.01  # floored off the bottom edge

    def test_pixel_floor_fraction_on_a_tall_pane_survives_unclamped(self) -> None:
        # Regression: on a tall pane the renderer's floor (a few grid rows) sits at
        # a fraction well below the old [0.1, 0.9] band, so a drag to the extreme
        # snapped back on release when the store reclamped. The degenerate band
        # must pass such a fraction through untouched, so the drag holds.
        state = WidgetState(TableStates())
        floor_fraction = 0.03  # e.g. 64px of grid in a ~2000px pane
        _store(state).set_ratio(floor_fraction)
        assert _store(state).ratio(0.6) == pytest.approx(floor_fraction)
        _store(state).set_ratio(0.97)  # symmetric detail-floor case
        assert _store(state).ratio(0.6) == pytest.approx(0.97)

    def test_non_finite_is_rejected_as_garbage(self) -> None:
        # NaN/inf never come from the renderer (top+bottom > 0 is guarded), but a
        # corrupt slot or a bad caller must not poison the split: set is ignored,
        # and a corrupted stored NaN reads back as the default.
        store = _store(WidgetState(TableStates()))
        store.set_ratio(0.4)
        store.set_ratio(math.nan)  # ignored — the good value stands
        assert store.ratio(0.6) == pytest.approx(0.4)
        store.set_ratio(math.inf)  # ignored too
        assert store.ratio(0.6) == pytest.approx(0.4)

    def test_an_out_of_band_default_is_confined(self) -> None:
        # A corrupt or extreme default can never collapse a pane on first render.
        assert _store(WidgetState(TableStates())).ratio(2.0) == 0.99

    def test_panes_are_isolated_per_scene(self) -> None:
        # Two scenes each keep their own divider; a drag in one never moves the
        # other. Per-scene isolation is the WidgetState boundary itself.
        scene_a, scene_b = WidgetState(TableStates()), WidgetState(TableStates())
        _store(scene_a).set_ratio(0.3)
        _store(scene_b).set_ratio(0.8)
        assert _store(scene_a).ratio(0.6) == pytest.approx(0.3)
        assert _store(scene_b).ratio(0.6) == pytest.approx(0.8)

    def test_two_panes_in_one_scene_do_not_collide(self) -> None:
        state = WidgetState(TableStates())
        _store(state, "left").set_ratio(0.3)
        _store(state, "right").set_ratio(0.7)
        assert _store(state, "left").ratio(0.6) == pytest.approx(0.3)
        assert _store(state, "right").ratio(0.6) == pytest.approx(0.7)

    def test_discard_for_clears_the_ratio(self) -> None:
        # A departed scene's dragged divider must not haunt a re-added same-id pane.
        state = WidgetState(TableStates())
        _store(state).set_ratio(0.3)
        state.discard_for("sp")
        assert _store(state).ratio(0.6) == 0.6  # back to the default


# -- render-order drive (spy) ----------------------------------------------


class _Recorder:
    """Shared ordered event log for the split-drive tests."""

    events: list[str]

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self.events = []
        return self


class _RecordingChildRenderer:
    """A child ``Renderer`` that logs its id when the skeleton renders it."""

    _id: str
    _rec: _Recorder

    def __new__(cls, elem: object, rec: _Recorder) -> Self:
        self = super().__new__(cls)
        self._id = cast("TextElement", elem).id
        self._rec = rec
        return self

    def begin(self) -> bool:
        self._rec.events.append(f"render:{self._id}")
        return True

    def paint(self) -> None: ...

    def end(self, *, opened: bool) -> None: ...


class _RecordingFactory:
    """A ``RendererFactory`` binding each child to a ``_RecordingChildRenderer``."""

    _rec: _Recorder

    def __new__(cls, rec: _Recorder) -> Self:
        self = super().__new__(cls)
        self._rec = rec
        return self

    def __call__(self, elem: object) -> Renderer:
        return _RecordingChildRenderer(elem, self._rec)


class _SpySplitRenderer:
    """A ``SplitPaneRenderer`` that logs each pane bracket and the divider."""

    _rec: _Recorder

    def __new__(cls, rec: _Recorder) -> Self:
        self = super().__new__(cls)
        self._rec = rec
        return self

    def begin(self) -> bool:
        return True

    def paint(self) -> None: ...

    def end(self, *, opened: bool) -> None: ...

    def open_first(self) -> None:
        self._rec.events.append("open_first")

    def close_first(self) -> None:
        self._rec.events.append("close_first")

    def draw_divider(self) -> None:
        self._rec.events.append("divider")

    def open_second(self) -> None:
        self._rec.events.append("open_second")

    def close_second(self) -> None:
        self._rec.events.append("close_second")


class _PlainRenderer:
    """A base ``Renderer`` with no split surface — not a SplitPaneRenderer."""

    def begin(self) -> bool:
        return True

    def paint(self) -> None: ...

    def end(self, *, opened: bool) -> None: ...


class TestRenderOrder:
    def test_split_brackets_top_then_divider_then_bottom(self) -> None:
        rec = _Recorder()
        split = _split()
        split.bind_renderer_factory(_RecordingFactory(rec))
        split._render_children(_SpySplitRenderer(rec))
        assert rec.events == [
            "open_first",
            "render:grid",
            "close_first",
            "divider",
            "open_second",
            "render:detail",
            "close_second",
        ]

    def test_split_requires_a_split_renderer(self) -> None:
        split = _split()
        assert isinstance(_PlainRenderer(), Renderer)
        assert not isinstance(_PlainRenderer(), SplitPaneRenderer)
        with pytest.raises(TypeError, match="SplitPaneRenderer"):
            split._render_children(_PlainRenderer())

    def test_a_detached_pane_renders_as_a_plain_stack_without_a_divider(self) -> None:
        # A patch removing the detail detaches a child (remove_child), leaving one
        # pane. With nothing to split, the remaining child renders through the
        # inherited plain stack — no divider, no SplitPaneRenderer required — so a
        # two-value unpack can never raise and kill the frame.
        rec = _Recorder()
        split = _split()
        split.bind_renderer_factory(_RecordingFactory(rec))
        split.remove_child(split.children[1])  # drop the detail pane
        assert len(split.children) == 1
        split._render_children(_PlainRenderer())  # a non-split renderer is accepted
        assert rec.events == ["render:grid"]  # the survivor renders, no split calls

    def test_a_fully_detached_split_renders_nothing(self) -> None:
        # Both panes gone: the stack is empty, so rendering is a no-op — never an
        # unpack error.
        rec = _Recorder()
        split = _split()
        split.bind_renderer_factory(_RecordingFactory(rec))
        split.remove_child(split.children[1])
        split.remove_child(split.children[0])
        assert split.children == ()
        split._render_children(_PlainRenderer())
        assert rec.events == []


# -- wire decode: the one-way degradation to a plain group ------------------


class TestWireDecode:
    def test_from_dict_names_the_group_decoder_that_rebuilds_the_split(self) -> None:
        # SplitPaneElement inherits GroupElement's encoder but not its __new__
        # signature, so the inherited from_dict would raise a confusing TypeError.
        # The override refuses explicitly, naming the decode path that works.
        with pytest.raises(ValueError, match="group decoder rebuilds"):
            SplitPaneElement.from_dict(_split().to_dict())

    def test_emitted_json_decodes_back_to_a_split_pane(
        self, element_factory: JsonElementFactory
    ) -> None:
        # The pane emits kind="group" with its split_ratio, and the group decoder
        # rebuilds the split pane from it, so a scene crossing to the Display as
        # JSON keeps the draggable divider (DES-111).
        wire = _split(0.3).to_dict()
        assert wire["kind"] == "group"
        assert wire["split_ratio"] == 0.3
        decoded = element_factory.element_from_dict(wire)
        assert type(decoded) is SplitPaneElement
        assert decoded.default_ratio == 0.3
        assert decoded.layout == "rows"
        assert [child.id for child in decoded.children] == ["grid", "detail"]


# -- geometry relationship (fake layout) -----------------------------------


class _SplitLayout:
    """A minimal split layout: two panes stacked with a divider between them.

    Faithful to the real renderer's structure, deliberately simpler than ImGui:
    the top pane fills ``ratio`` of the usable height at the top, the divider is a
    thin band under it, and the bottom pane fills the rest. Enough to assert the
    y-ordering and non-overlap the ImGui splitter must keep.
    """

    _avail: float
    _thickness: float
    _ratio: float
    _y: float
    rects: dict[str, tuple[float, float]]

    def __new__(cls, avail: float, thickness: float, ratio: float) -> Self:
        self = super().__new__(cls)
        self._avail = avail
        self._thickness = thickness
        self._ratio = ratio
        self._y = 0.0
        self.rects = {}
        return self

    def open(self, name: str, height: float) -> None:
        """Record a pane spanning ``height`` at the running cursor and advance."""
        self.rects[name] = (self._y, self._y + height)
        self._y += height

    def open_divider(self) -> None:
        """Record the divider band at the running cursor."""
        self.open("divider", self._thickness)

    def top_height(self) -> float:
        return self._ratio * (self._avail - self._thickness)

    def bottom_height(self) -> float:
        return (self._avail - self._thickness) - self.top_height()


class _LayoutSplitRenderer:
    """A ``SplitPaneRenderer`` driving ``_SplitLayout`` — top, divider, bottom."""

    _layout: _SplitLayout

    def __new__(cls, layout: _SplitLayout) -> Self:
        self = super().__new__(cls)
        self._layout = layout
        return self

    def begin(self) -> bool:
        return True

    def paint(self) -> None: ...

    def end(self, *, opened: bool) -> None: ...

    def open_first(self) -> None:
        self._layout.open("top", self._layout.top_height())

    def close_first(self) -> None: ...

    def draw_divider(self) -> None:
        self._layout.open_divider()

    def open_second(self) -> None:
        self._layout.open("bottom", self._layout.bottom_height())

    def close_second(self) -> None: ...


class _NullChildFactory:
    """A ``RendererFactory`` whose child renderers paint nothing."""

    def __call__(self, elem: object) -> Renderer:
        _ = elem
        return _PlainRenderer()


class TestSplitGeometry:
    def test_grid_sits_above_divider_above_detail_without_overlap(self) -> None:
        layout = _SplitLayout(avail=400.0, thickness=8.0, ratio=0.6)
        split = _split(0.6)
        split.bind_renderer_factory(_NullChildFactory())
        split._render_children(_LayoutSplitRenderer(layout))

        top_lo, top_hi = layout.rects["top"]
        div_lo, div_hi = layout.rects["divider"]
        bot_lo, bot_hi = layout.rects["bottom"]
        # y-ordering: grid, then divider, then detail — each begins where the
        # previous ended, so the three bands are contiguous and disjoint.
        assert top_hi == div_lo
        assert div_hi == bot_lo
        assert top_lo < div_lo < bot_lo
        # Non-overlap and full coverage of the available height.
        assert top_lo == 0.0
        assert bot_hi == pytest.approx(400.0)
        # The default ratio gives the grid the larger share.
        assert (top_hi - top_lo) > (bot_hi - bot_lo)


# -- real splitter_behavior signature guard --------------------------------


def _parse_params(fn: object) -> list[tuple[str, str, bool]]:
    """Parse ``[(name, annotation, required)]`` from a nanobind doc signature.

    ``inspect.signature`` raises on nanobind bindings, so read the first doc
    line: ``splitter_behavior(bb: ...ImRect, id_: int, ..., bg_col: int = 0)``. No
    parameter annotation contains a comma (they are dotted paths), so the split on
    comma is safe up to the ``->`` return. ``required`` is False for a trailing
    optional (a param carrying a ``=`` default) — the call site need not supply it.
    """
    doc = (fn.__doc__ or "").splitlines()[0]
    inner = doc[doc.index("(") + 1 : doc.rindex(") ->")]
    params: list[tuple[str, str, bool]] = []
    for raw in inner.split(","):
        part = raw.strip()
        if not part:
            continue
        name = part.split(":")[0].split("=")[0].strip()
        annotation = part.split(":", 1)[1].split("=")[0].strip() if ":" in part else ""
        params.append((name, annotation, "=" not in part))
    return params


def _return_arity(fn: object) -> int:
    """Return the arity of a ``-> tuple[...]`` return from the doc signature."""
    doc = (fn.__doc__ or "").splitlines()[0]
    inner = doc[doc.rindex("tuple[") + len("tuple[") : doc.rindex("]")]
    return len(inner.split(","))


class _RealSignatureSplitter:
    """A ``splitter_behavior`` double validating each call against the binding.

    It requires the call to supply *exactly* the binding's required (non-default)
    positional args — so a dropped argument fails as loudly as an added one — and
    binds each to its parameter, rejecting a type mismatch: a ``float`` in the
    ``int`` ``id_`` slot, or a value whose class does not match the ``ImRect`` /
    ``Axis`` slot, the shape a reordered or drifted call site would produce. It
    returns a tuple of the binding's declared return arity, so the renderer's
    ``held, top, bottom = ...`` unpack pins that arity too.
    """

    _params: list[tuple[str, str, bool]]
    _required: int
    _arity: int
    __slots__ = ("_arity", "_params", "_required")

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._params = _parse_params(imgui.internal.splitter_behavior)
        self._required = sum(1 for _, _, required in self._params if required)
        self._arity = _return_arity(imgui.internal.splitter_behavior)
        return self

    def __call__(self, *args: object) -> tuple[object, ...]:
        # The call site also sets the reach and the hover delay.
        passed = self._required + 2
        if len(args) != passed:
            msg = f"{len(args)} positional args, binding requires exactly {passed}"
            raise TypeError(msg)
        for value, (name, annotation, _required) in zip(
            args, self._params, strict=False
        ):
            self._check(name, annotation, value)
        return (True, *([100.0] * (self._arity - 1)))

    @staticmethod
    def _check(name: str, annotation: str, value: object) -> None:
        if annotation == "int":
            if isinstance(value, bool) or not isinstance(value, int):
                raise TypeError(f"{name!r} expects int, got {type(value).__name__}")
        elif annotation == "float":
            if isinstance(value, bool) or not isinstance(value, int | float):
                raise TypeError(f"{name!r} expects float, got {type(value).__name__}")
        elif type(value).__name__ != annotation.rsplit(".", maxsplit=1)[-1]:
            got = type(value).__name__
            raise TypeError(f"{name!r} expects {annotation}, got {got}")


class _StoreFactory:
    """A minimal factory exposing the ``widget_state`` the store is keyed on."""

    _state: WidgetState
    __slots__ = ("_state",)

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._state = WidgetState(TableStates())
        return self

    @property
    def widget_state(self) -> WidgetState:
        return self._state

    @property
    def popups(self) -> MagicMock:
        popups = MagicMock()
        popups.scene.local = "s"
        return popups


def _fake_split_imgui(splitter: _RealSignatureSplitter) -> MagicMock:
    """A fake ``imgui`` for the renderer: real geometry types, faked frame calls.

    ``ImRect``/``Axis``/``ImVec2`` are the real (context-free) constructors so the
    call passes genuine types into the splitter double; the calls that need a live
    frame (``get_id``, cursor/region, ``dummy``) are stubbed.
    """
    fake = MagicMock()
    fake.get_id.return_value = 7
    fake.get_content_region_avail.return_value = imgui.ImVec2(400.0, 300.0)
    fake.get_cursor_screen_pos.return_value = imgui.ImVec2(0.0, 100.0)
    fake.get_text_line_height_with_spacing.return_value = 16.0
    fake.ImVec2 = imgui.ImVec2
    fake.internal.ImRect = imgui.internal.ImRect
    fake.internal.Axis = imgui.internal.Axis
    fake.internal.splitter_behavior = splitter
    return fake


class TestSplitterSignature:
    def test_draw_divider_binds_to_the_installed_splitter_signature(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # Drive the real renderer against the real binding's signature: the call
        # site's positional order and 3-tuple unpack must bind cleanly, and the
        # held drag must persist the new ratio into the store.
        splitter = _RealSignatureSplitter()
        monkeypatch.setattr(
            "punt_lux.display.renderers.imgui.split_axis.imgui",
            _fake_split_imgui(splitter),
        )
        factory = cast("ImGuiRendererFactory", _StoreFactory())
        renderer = ImGuiSplitPaneRenderer(_split(), factory)
        renderer.draw_divider()  # raises TypeError on any signature mismatch
        # held=True with top==bottom==100 → the store records the 0.5 split.
        store = _store(factory.widget_state)
        assert store.ratio(0.6) == pytest.approx(0.5)

    def test_the_guard_reproduces_a_drifted_call_site(self) -> None:
        # A float bound to the int ``id_`` slot — the shape a reordered call site
        # (size where the id belongs) produces — is caught, not passed to a live
        # frame.
        splitter = _RealSignatureSplitter()
        rect = imgui.internal.ImRect(0.0, 0.0, 10.0, 8.0)
        with pytest.raises(TypeError, match="id_"):
            splitter(
                rect, 3.0, imgui.internal.Axis.y, 100.0, 100.0, 64.0, 48.0, 4.0, 0.0
            )

    def test_the_guard_rejects_a_dropped_argument(self) -> None:
        # A call site that DROPS an argument (eight, not nine) fails as loudly
        # as one that reorders them.
        splitter = _RealSignatureSplitter()
        rect = imgui.internal.ImRect(0.0, 0.0, 10.0, 8.0)
        with pytest.raises(TypeError, match="requires exactly"):
            splitter(rect, 7, imgui.internal.Axis.y, 100.0, 100.0, 64.0, 48.0, 4.0)

    def test_the_guard_accepts_exactly_the_passed_arity_and_rejects_more(
        self,
    ) -> None:
        # The seven required params, the reach and the hover delay bind cleanly;
        # a tenth positional the call site should not supply is rejected.
        splitter = _RealSignatureSplitter()
        rect = imgui.internal.ImRect(0.0, 0.0, 10.0, 8.0)
        sizes = (100.0, 100.0, 64.0, 48.0)
        nine = (rect, 7, imgui.internal.Axis.y, *sizes, 4.0, 0.04)
        assert splitter(*nine) == (True, 100.0, 100.0)  # binds, returns 3-tuple
        with pytest.raises(TypeError, match="requires exactly"):
            splitter(*nine, 0)

    def test_the_guard_pins_the_three_tuple_return_arity(self) -> None:
        # The renderer unpacks three values; the binding must declare three.
        assert _return_arity(imgui.internal.splitter_behavior) == 3


# -- factory dispatch guard -------------------------------------------------


class TestFactoryDispatch:
    def test_factory_resolves_the_split_to_its_own_renderer(self) -> None:
        # SplitPaneElement isinstance-matches both its own dispatch entry and
        # GroupElement's; a reorder would silently downgrade it to an inert
        # stacked group. A real factory must yield the split renderer.
        factory = ImGuiRendererFactory(
            widget_state=WidgetState(TableStates()),
            popups=PopupLedger(),
            texture_cache=cast("TextureCache", MagicMock()),
            emit=lambda _payload: None,
            markdown_host=MarkdownHost.detached(),
        )
        assert isinstance(factory(_split()), ImGuiSplitPaneRenderer)


# -- side by side -----------------------------------------------------------


def _wire_split(layout: str, count: int = 2) -> dict[str, object]:
    children = [{"kind": "text", "id": f"t{i}", "content": "x"} for i in range(count)]
    return {
        "kind": "group",
        "id": "sp",
        "layout": layout,
        "split_ratio": 0.28,
        "children": children,
    }


class TestColumnsSplit:
    def test_a_columns_group_with_a_ratio_decodes_to_a_split(
        self, element_factory: JsonElementFactory
    ) -> None:
        decoded = element_factory.element_from_dict(_wire_split("columns"))
        assert type(decoded) is SplitPaneElement
        assert decoded.layout == "columns"
        assert decoded.to_dict()["layout"] == "columns"

    @pytest.mark.parametrize("count", [1, 3])
    def test_other_than_two_children_is_refused_with_the_count(
        self, element_factory: JsonElementFactory, count: int
    ) -> None:
        with pytest.raises(ValueError, match=f"exactly two children.*{count} children"):
            element_factory.element_from_dict(_wire_split("columns", count))

    def test_a_detached_side_renders_as_a_plain_stack(self) -> None:
        rec = _Recorder()
        split = SplitPaneElement(
            id="sp",
            top=TextElement(id="grid", content="grid"),
            bottom=TextElement(id="detail", content="detail"),
            layout="columns",
        )
        split.bind_renderer_factory(_RecordingFactory(rec))
        split.remove_child(split.children[1])
        split._render_children(_PlainRenderer())
        assert rec.events == ["render:grid"]
