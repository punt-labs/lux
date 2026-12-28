"""Scenario — declarative description of one business-event-loop case.

A scenario is data, not a bespoke test function. It names the element
tree to show, the interactive element to inject, what that interaction
must look like at the boundary (``InteractionExpectation``), how the
target announces its business event (``PublishSource``), what the
handler-driven dispatch re-push must reflect (``RepushEffect``), the
agent's multi-patch return-path reaction, and the display-only leaf whose
re-pushed presence proves a mixed interactive/non-interactive composition
round-tripped.

The loop invariants (I1-I6) are expressed once in ``invariants.py`` and
run over every registered scenario, reading these fields — so adding a
migrated element is one more ``Scenario`` value, not new assertion code.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Self

from .publish_source import PayloadPublish, PublishSource, WirePublish
from .repush_effect import PropAfterDispatch, RemovedAfterDispatch, RepushEffect

__all__ = [
    "COLOR_COMMIT_VALUE",
    "COMBO_COMMIT_INDEX",
    "DRAW_CLICK_REGION",
    "INPUT_COMMIT_TEXT",
    "MARKDOWN_LINK_HREF",
    "NUMBER_COMMIT_VALUE",
    "RADIO_COMMIT_INDEX",
    "SCENARIOS",
    "SLIDER_COMMIT_VALUE",
    "InteractionExpectation",
    "ReactPatch",
    "Scenario",
]

# The text an input_text edit commits in the loop. Shared with the agent's
# synthetic-event builder so the injected interaction and the re-push assertion
# agree (an edit has no structural source for its text, unlike a tab switch).
INPUT_COMMIT_TEXT = "Ada Lovelace"

# The float a slider drag commits in the loop — in range for the scenario's
# [0, 100] slider. Shared with the agent's synthetic-event builder for the same
# reason: a drag has no structural source for its value.
SLIDER_COMMIT_VALUE = 42.5

# The hex color a color_picker drag commits in the loop. Shared with the agent's
# synthetic-event builder for the same reason: a color drag has no structural
# source for its value.
COLOR_COMMIT_VALUE = "#3366CC"

# The number an input_number edit commits in the loop — in range for the
# scenario's [0, 100] input. Shared with the agent's synthetic-event builder for
# the same reason: a typed number has no structural source for its value.
NUMBER_COMMIT_VALUE = 33.0

# The index a combo pick commits in the loop — the second item of the scenario's
# three-item combo. Shared with the agent's synthetic-event builder: a pick's
# structural source is the chosen index, but the agent injects a fixed target.
COMBO_COMMIT_INDEX = 1

# The index a radio pick commits in the loop — the second item of the scenario's
# three-item radio group. Shared with the agent's synthetic-event builder for the
# same reason as the combo: the agent injects a fixed target index.
RADIO_COMMIT_INDEX = 1

# The relative link a markdown click hands the agent — a target the Display
# cannot open itself. Shared with the agent's synthetic-event builder.
MARKDOWN_LINK_HREF = "docs/README.md"

# The named region of a drawing the loop clicks. Shared with the agent's
# synthetic-event builder.
DRAW_CLICK_REGION = "north"


@dataclass(frozen=True, slots=True)
class InteractionExpectation:
    """The boundary shape one injected interaction must produce (I1).

    ``event_kind`` is the wire discriminator the Hub reads
    (``button_clicked`` / ``value_changed``); ``value`` is the wire
    payload the ``RemoteDispatchGroup`` stamps — ``True`` for a button, the
    new boolean for a checkbox toggle.
    """

    event_kind: str
    value: object
    # The payload is a showing number the Hub assigned, so only its kind is
    # known ahead of time; the Hub accepting the close proves it was current.
    value_is_generation: bool = False
    # A region click crosses as ``generation:revision:region``; the two numbers
    # are the Hub's, so only the region's name is known ahead of time.
    value_is_region: bool = False

    def assert_crossed(self, value: object) -> None:
        """Assert the crossed wire ``value`` is the one this interaction sends."""
        if self.value_is_generation:
            assert isinstance(value, int) and value > 0
        elif self.value_is_region:
            assert isinstance(value, str)
            generation, revision, region = value.split(":", 2)
            assert int(generation) > 0 and int(revision) >= 0
            assert region == self.value
        else:
            assert value == self.value


@dataclass(frozen=True, slots=True)
class ReactPatch:
    """One field the agent patches on the return path (I5).

    After the agent receives the published business event it reacts by
    setting ``field`` to ``value`` on ``element_id`` and re-pushing. A
    realistic reaction is several patches at once (advance a bar AND
    relabel it), so a scenario carries a tuple of these.
    """

    element_id: str
    field: str
    value: object


@dataclass(frozen=True, slots=True)
class Scenario:
    """One composed surface plus the full loop it must round-trip."""

    name: str
    scene_id: str
    elements: tuple[Mapping[str, object], ...]
    target_element_id: str
    interaction: InteractionExpectation
    publish: PublishSource
    react: tuple[ReactPatch, ...]
    display_only_id: str
    repush: RepushEffect

    @property
    def topic(self) -> str:
        """Return the business topic the agent subscribes and I3 asserts."""
        return self.publish.topic

    @classmethod
    def group_button_progress(cls) -> Self:
        """A group holding a publishing button and a display-only progress.

        The button publishes ``ticket_opened`` on click (wire sugar), and the
        payload names the click and the button it landed on. Its noop+publish
        handler does not touch scene state, so the dispatch re-push carries the
        button unchanged. The agent reacts by advancing and relabelling the
        progress bar.
        """
        return cls(
            name="group-button-progress",
            scene_id="e2e-loop-scene",
            elements=(
                {
                    "kind": "group",
                    "id": "surface",
                    "layout": "rows",
                    "children": (
                        {
                            "kind": "button",
                            "id": "open-ticket",
                            "label": "Open ticket",
                            "publish": ["ticket_opened"],
                        },
                        {
                            "kind": "progress",
                            "id": "ticket-progress",
                            "fraction": 0.0,
                            "label": "idle",
                        },
                    ),
                },
            ),
            target_element_id="open-ticket",
            interaction=InteractionExpectation(event_kind="button_clicked", value=True),
            publish=WirePublish.click("ticket_opened"),
            react=(
                ReactPatch(element_id="ticket-progress", field="fraction", value=1.0),
                ReactPatch(element_id="ticket-progress", field="label", value="done"),
            ),
            display_only_id="ticket-progress",
            repush=PropAfterDispatch(
                element_id="open-ticket", field="label", value="Open ticket"
            ),
        )

    @classmethod
    def group_checkbox_progress(cls) -> Self:
        """A group holding a publishing checkbox and a display-only progress.

        Toggling the checkbox crosses as ``value_changed`` (value ``True``);
        the built-in state-sync handler flips the Hub value ``False``→``True``,
        so the dispatch re-push carries the mutated value. A wire ``handlers``
        entry publishes ``box_toggled``.
        """
        return cls(
            name="group-checkbox-progress",
            scene_id="e2e-checkbox-scene",
            elements=(
                {
                    "kind": "group",
                    "id": "chk-surface",
                    "layout": "rows",
                    "children": (
                        {
                            "kind": "checkbox",
                            "id": "toggle-box",
                            "label": "Toggle",
                            "value": False,
                            "handlers": [
                                {
                                    "event": "changed",
                                    "factory": "noop",
                                    "wrap": [
                                        {
                                            "decorator": "publish",
                                            "topics": ["box_toggled"],
                                        }
                                    ],
                                }
                            ],
                        },
                        {
                            "kind": "progress",
                            "id": "chk-progress",
                            "fraction": 0.0,
                            "label": "idle",
                        },
                    ),
                },
            ),
            target_element_id="toggle-box",
            interaction=InteractionExpectation(event_kind="value_changed", value=True),
            publish=WirePublish.value("box_toggled", value=True),
            react=(
                ReactPatch(element_id="chk-progress", field="fraction", value=1.0),
                ReactPatch(element_id="chk-progress", field="label", value="checked"),
            ),
            display_only_id="chk-progress",
            repush=PropAfterDispatch(
                element_id="toggle-box", field="value", value=True, flipped=True
            ),
        )

    @classmethod
    def group_selectable_progress(cls) -> Self:
        """A group holding a publishing selectable row and a display-only progress.

        Clicking the row crosses as ``value_changed`` (value ``True``); the
        built-in state-sync handler flips the Hub ``selected`` ``False``→``True``,
        so the dispatch re-push carries the mutated value. A wire ``handlers``
        entry publishes ``row_selected``. Proves the bool-atomic selectable rides
        the faithful boundary like the checkbox, keyed on ``selected``.
        """
        return cls(
            name="group-selectable-progress",
            scene_id="e2e-selectable-scene",
            elements=(
                {
                    "kind": "group",
                    "id": "sel-surface",
                    "layout": "rows",
                    "children": (
                        {
                            "kind": "selectable",
                            "id": "row-field",
                            "label": "Bass boost",
                            "selected": False,
                            "handlers": [
                                {
                                    "event": "changed",
                                    "factory": "noop",
                                    "wrap": [
                                        {
                                            "decorator": "publish",
                                            "topics": ["row_selected"],
                                        }
                                    ],
                                }
                            ],
                        },
                        {
                            "kind": "progress",
                            "id": "sel-progress",
                            "fraction": 0.0,
                            "label": "idle",
                        },
                    ),
                },
            ),
            target_element_id="row-field",
            interaction=InteractionExpectation(event_kind="value_changed", value=True),
            publish=WirePublish.value("row_selected", value=True),
            react=(
                ReactPatch(element_id="sel-progress", field="fraction", value=1.0),
                ReactPatch(element_id="sel-progress", field="label", value="selected"),
            ),
            display_only_id="sel-progress",
            repush=PropAfterDispatch(
                element_id="row-field", field="selected", value=True, flipped=True
            ),
        )

    @classmethod
    def group_input_text_progress(cls) -> Self:
        """A group holding a publishing input_text and a display-only progress.

        Committing an edit crosses as ``value_changed`` carrying the final text;
        the built-in state-sync handler writes the Hub ``value`` (``""`` -> the
        committed text), so the dispatch re-push carries the mutated text. A wire
        ``handlers`` entry publishes ``name_entered``; the agent reacts by
        advancing the bar.
        """
        return cls(
            name="group-input-text-progress",
            scene_id="e2e-input-text-scene",
            elements=(
                {
                    "kind": "group",
                    "id": "it-surface",
                    "layout": "rows",
                    "children": (
                        {
                            "kind": "input_text",
                            "id": "name-field",
                            "label": "Name",
                            "value": "",
                            "handlers": [
                                {
                                    "event": "changed",
                                    "factory": "noop",
                                    "wrap": [
                                        {
                                            "decorator": "publish",
                                            "topics": ["name_entered"],
                                        }
                                    ],
                                }
                            ],
                        },
                        {
                            "kind": "progress",
                            "id": "it-progress",
                            "fraction": 0.0,
                            "label": "idle",
                        },
                    ),
                },
            ),
            target_element_id="name-field",
            interaction=InteractionExpectation(
                event_kind="value_changed", value=INPUT_COMMIT_TEXT
            ),
            publish=WirePublish.value("name_entered", value=INPUT_COMMIT_TEXT),
            react=(
                ReactPatch(element_id="it-progress", field="fraction", value=1.0),
                ReactPatch(element_id="it-progress", field="label", value="entered"),
            ),
            display_only_id="it-progress",
            repush=PropAfterDispatch(
                element_id="name-field",
                field="value",
                value=INPUT_COMMIT_TEXT,
                flipped=True,
            ),
        )

    @classmethod
    def group_slider_progress(cls) -> Self:
        """A group holding a publishing slider and a display-only progress.

        Committing a drag crosses as ``value_changed`` carrying the final float;
        the built-in state-sync handler writes the Hub ``value`` (``0`` -> the
        committed float), so the dispatch re-push carries the mutated value. A
        wire ``handlers`` entry publishes ``level_changed``; the agent reacts by
        advancing the bar.
        """
        return cls(
            name="group-slider-progress",
            scene_id="e2e-slider-scene",
            elements=(
                {
                    "kind": "group",
                    "id": "sl-surface",
                    "layout": "rows",
                    "children": (
                        {
                            "kind": "slider",
                            "id": "level-field",
                            "label": "Level",
                            "value": 0.0,
                            "min": 0.0,
                            "max": 100.0,
                            "handlers": [
                                {
                                    "event": "changed",
                                    "factory": "noop",
                                    "wrap": [
                                        {
                                            "decorator": "publish",
                                            "topics": ["level_changed"],
                                        }
                                    ],
                                }
                            ],
                        },
                        {
                            "kind": "progress",
                            "id": "sl-progress",
                            "fraction": 0.0,
                            "label": "idle",
                        },
                    ),
                },
            ),
            target_element_id="level-field",
            interaction=InteractionExpectation(
                event_kind="value_changed", value=SLIDER_COMMIT_VALUE
            ),
            publish=WirePublish.value("level_changed", value=SLIDER_COMMIT_VALUE),
            react=(
                ReactPatch(element_id="sl-progress", field="fraction", value=1.0),
                ReactPatch(element_id="sl-progress", field="label", value="set"),
            ),
            display_only_id="sl-progress",
            repush=PropAfterDispatch(
                element_id="level-field",
                field="value",
                value=SLIDER_COMMIT_VALUE,
                flipped=True,
            ),
        )

    @classmethod
    def group_input_number_progress(cls) -> Self:
        """A group holding a publishing input_number and a display-only progress.

        Committing an edit crosses as ``value_changed`` carrying the final number;
        the built-in state-sync handler writes the Hub ``value`` (``0`` -> the
        committed number), so the dispatch re-push carries the mutated value. A
        wire ``handlers`` entry publishes ``qty_changed``; the agent reacts by
        advancing the bar. Proves the fourth non-atomic mutable kind rides the
        faithful boundary as a plain number, exactly like the slider.
        """
        return cls(
            name="group-input-number-progress",
            scene_id="e2e-input-number-scene",
            elements=(
                {
                    "kind": "group",
                    "id": "in-surface",
                    "layout": "rows",
                    "children": (
                        {
                            "kind": "input_number",
                            "id": "qty-field",
                            "label": "Qty",
                            "value": 0.0,
                            "min": 0.0,
                            "max": 100.0,
                            "handlers": [
                                {
                                    "event": "changed",
                                    "factory": "noop",
                                    "wrap": [
                                        {
                                            "decorator": "publish",
                                            "topics": ["qty_changed"],
                                        }
                                    ],
                                }
                            ],
                        },
                        {
                            "kind": "progress",
                            "id": "in-progress",
                            "fraction": 0.0,
                            "label": "idle",
                        },
                    ),
                },
            ),
            target_element_id="qty-field",
            interaction=InteractionExpectation(
                event_kind="value_changed", value=NUMBER_COMMIT_VALUE
            ),
            publish=WirePublish.value("qty_changed", value=NUMBER_COMMIT_VALUE),
            react=(
                ReactPatch(element_id="in-progress", field="fraction", value=1.0),
                ReactPatch(element_id="in-progress", field="label", value="entered"),
            ),
            display_only_id="in-progress",
            repush=PropAfterDispatch(
                element_id="qty-field",
                field="value",
                value=NUMBER_COMMIT_VALUE,
                flipped=True,
            ),
        )

    @classmethod
    def group_color_picker_progress(cls) -> Self:
        """A group holding a publishing color_picker and a display-only progress.

        Committing a drag crosses as ``value_changed`` carrying the final hex
        string; the built-in state-sync handler writes the Hub ``value``
        (``#FFFFFF`` -> the committed hex), so the dispatch re-push carries the
        mutated value. A wire ``handlers`` entry publishes ``color_changed``; the
        agent reacts by advancing the bar. Proves the migrated tuple-carrier
        picker rides the faithful boundary as a plain hex ``str``.
        """
        return cls(
            name="group-color-picker-progress",
            scene_id="e2e-color-picker-scene",
            elements=(
                {
                    "kind": "group",
                    "id": "cp-surface",
                    "layout": "rows",
                    "children": (
                        {
                            "kind": "color_picker",
                            "id": "fill-field",
                            "label": "Fill",
                            "value": "#FFFFFF",
                            "handlers": [
                                {
                                    "event": "changed",
                                    "factory": "noop",
                                    "wrap": [
                                        {
                                            "decorator": "publish",
                                            "topics": ["color_changed"],
                                        }
                                    ],
                                }
                            ],
                        },
                        {
                            "kind": "progress",
                            "id": "cp-progress",
                            "fraction": 0.0,
                            "label": "idle",
                        },
                    ),
                },
            ),
            target_element_id="fill-field",
            interaction=InteractionExpectation(
                event_kind="value_changed", value=COLOR_COMMIT_VALUE
            ),
            publish=WirePublish.value("color_changed", value=COLOR_COMMIT_VALUE),
            react=(
                ReactPatch(element_id="cp-progress", field="fraction", value=1.0),
                ReactPatch(element_id="cp-progress", field="label", value="picked"),
            ),
            display_only_id="cp-progress",
            repush=PropAfterDispatch(
                element_id="fill-field",
                field="value",
                value=COLOR_COMMIT_VALUE,
                flipped=True,
            ),
        )

    @classmethod
    def group_combo_progress(cls) -> Self:
        """A group holding a publishing combo and a display-only progress.

        Picking an item crosses as ``value_changed`` carrying the selected index
        (an ``int``); the built-in state-sync handler writes the Hub ``selected``
        (``0`` -> the picked index), so the dispatch re-push carries the mutated
        index. A wire ``handlers`` entry publishes ``option_selected``; the agent
        reacts by advancing the bar. Proves the atomic-selection combo rides the
        faithful boundary as a plain ``int`` index, like the checkbox's bool.
        """
        return cls(
            name="group-combo-progress",
            scene_id="e2e-combo-scene",
            elements=(
                {
                    "kind": "group",
                    "id": "co-surface",
                    "layout": "rows",
                    "children": (
                        {
                            "kind": "combo",
                            "id": "option-field",
                            "label": "Option",
                            "items": ("Alpha", "Beta", "Gamma"),
                            "selected": 0,
                            "handlers": [
                                {
                                    "event": "changed",
                                    "factory": "noop",
                                    "wrap": [
                                        {
                                            "decorator": "publish",
                                            "topics": ["option_selected"],
                                        }
                                    ],
                                }
                            ],
                        },
                        {
                            "kind": "progress",
                            "id": "co-progress",
                            "fraction": 0.0,
                            "label": "idle",
                        },
                    ),
                },
            ),
            target_element_id="option-field",
            interaction=InteractionExpectation(
                event_kind="value_changed", value=COMBO_COMMIT_INDEX
            ),
            publish=WirePublish.value("option_selected", value=COMBO_COMMIT_INDEX),
            react=(
                ReactPatch(element_id="co-progress", field="fraction", value=1.0),
                ReactPatch(element_id="co-progress", field="label", value="selected"),
            ),
            display_only_id="co-progress",
            repush=PropAfterDispatch(
                element_id="option-field",
                field="selected",
                value=COMBO_COMMIT_INDEX,
                flipped=True,
            ),
        )

    @classmethod
    def group_radio_progress(cls) -> Self:
        """A group holding a publishing radio and a display-only progress.

        Picking an item crosses as ``value_changed`` carrying the selected index
        (an ``int``); the built-in state-sync handler writes the Hub ``selected``
        (``0`` -> the picked index), so the dispatch re-push carries the mutated
        index. A wire ``handlers`` entry publishes ``choice_selected``; the agent
        reacts by advancing the bar. Proves the atomic-selection radio rides the
        faithful boundary as a plain ``int`` index, like the combo's.
        """
        return cls(
            name="group-radio-progress",
            scene_id="e2e-radio-scene",
            elements=(
                {
                    "kind": "group",
                    "id": "ra-surface",
                    "layout": "rows",
                    "children": (
                        {
                            "kind": "radio",
                            "id": "choice-field",
                            "label": "Choice",
                            "items": ("Alpha", "Beta", "Gamma"),
                            "selected": 0,
                            "handlers": [
                                {
                                    "event": "changed",
                                    "factory": "noop",
                                    "wrap": [
                                        {
                                            "decorator": "publish",
                                            "topics": ["choice_selected"],
                                        }
                                    ],
                                }
                            ],
                        },
                        {
                            "kind": "progress",
                            "id": "ra-progress",
                            "fraction": 0.0,
                            "label": "idle",
                        },
                    ),
                },
            ),
            target_element_id="choice-field",
            interaction=InteractionExpectation(
                event_kind="value_changed", value=RADIO_COMMIT_INDEX
            ),
            publish=WirePublish.value("choice_selected", value=RADIO_COMMIT_INDEX),
            react=(
                ReactPatch(element_id="ra-progress", field="fraction", value=1.0),
                ReactPatch(element_id="ra-progress", field="label", value="selected"),
            ),
            display_only_id="ra-progress",
            repush=PropAfterDispatch(
                element_id="choice-field",
                field="selected",
                value=RADIO_COMMIT_INDEX,
                flipped=True,
            ),
        )

    @classmethod
    def collapsing_header_toggle_progress(cls) -> Self:
        """A collapsing_header beside a display-only progress (the interactive loop).

        The injected interaction is a ``header_toggled`` carrying ``True``; the
        built-in state-sync flips the Hub ``open`` ``False``→``True``, so the
        dispatch re-push carries the mutated ``open``. A wire ``handlers`` entry
        publishes ``header_expanded``; the agent reacts by advancing the bar.
        This proves the header toggle crosses the faithful boundary, the Hub
        updates the authoritative view-state once, and the re-push reflects it.
        """
        return cls(
            name="collapsing-header-toggle-progress",
            scene_id="e2e-header-scene",
            elements=(
                {
                    "kind": "group",
                    "id": "hdr-surface",
                    "layout": "rows",
                    "children": (
                        {
                            "kind": "collapsing_header",
                            "id": "disclosure",
                            "label": "Details",
                            "open": False,
                            "children": (
                                {"kind": "text", "id": "hdr-body", "content": "hidden"},
                            ),
                            "handlers": [
                                {
                                    "event": "header_toggled",
                                    "factory": "noop",
                                    "wrap": [
                                        {
                                            "decorator": "publish",
                                            "topics": ["header_expanded"],
                                        }
                                    ],
                                }
                            ],
                        },
                        {
                            "kind": "progress",
                            "id": "hdr-progress",
                            "fraction": 0.0,
                            "label": "idle",
                        },
                    ),
                },
            ),
            target_element_id="disclosure",
            interaction=InteractionExpectation(event_kind="header_toggled", value=True),
            publish=WirePublish.header("header_expanded", open_=True),
            react=(
                ReactPatch(element_id="hdr-progress", field="fraction", value=1.0),
                ReactPatch(element_id="hdr-progress", field="label", value="expanded"),
            ),
            display_only_id="hdr-progress",
            repush=PropAfterDispatch(
                element_id="disclosure", field="open", value=True, flipped=True
            ),
        )

    @classmethod
    def collapsing_header_button_progress(cls) -> Self:
        """A collapsing_header whose child publishes (the child-forwarding loop).

        The header holds a publishing ``button`` and a display-only ``progress``.
        The button — not the header — is the injected target; it publishes
        ``ticket_opened``. This proves the container forwards its child's remote
        wrap through the flattened children, complementing the interactive
        Scenario's proof that the container wraps *itself*.
        """
        return cls(
            name="collapsing-header-button-progress",
            scene_id="e2e-header-child-scene",
            elements=(
                {
                    "kind": "collapsing_header",
                    "id": "section",
                    "label": "Actions",
                    "open": True,
                    "children": (
                        {
                            "kind": "button",
                            "id": "open-ticket",
                            "label": "Open ticket",
                            "publish": ["ticket_opened"],
                        },
                        {
                            "kind": "progress",
                            "id": "hdr-child-progress",
                            "fraction": 0.0,
                            "label": "idle",
                        },
                    ),
                },
            ),
            target_element_id="open-ticket",
            interaction=InteractionExpectation(event_kind="button_clicked", value=True),
            publish=WirePublish.click("ticket_opened"),
            react=(
                ReactPatch(
                    element_id="hdr-child-progress", field="fraction", value=1.0
                ),
                ReactPatch(
                    element_id="hdr-child-progress", field="label", value="done"
                ),
            ),
            display_only_id="hdr-child-progress",
            repush=PropAfterDispatch(
                element_id="open-ticket", field="label", value="Open ticket"
            ),
        )

    @classmethod
    def tab_bar_change_progress(cls) -> Self:
        """A tab bar beside a display-only progress (the interactive loop).

        The injected interaction is a ``tab_changed`` carrying the second tab's
        stable ``tab_id`` (never an index); the built-in state-sync flips the
        Hub ``active_tab`` ``overview``→``details``, so the re-push
        carries the mutated selection. A wire ``handlers`` entry publishes
        ``tab_selected``; the agent reacts by advancing the bar.
        """
        return cls(
            name="tab-bar-change-progress",
            scene_id="e2e-tab-scene",
            elements=(
                {
                    "kind": "group",
                    "id": "tab-surface",
                    "layout": "rows",
                    "children": (
                        {
                            "kind": "tab_bar",
                            "id": "switcher",
                            "active_tab": "overview",
                            "tabs": (
                                {
                                    "id": "overview",
                                    "label": "Overview",
                                    "children": (
                                        {
                                            "kind": "text",
                                            "id": "ov-body",
                                            "content": "overview",
                                        },
                                    ),
                                },
                                {
                                    "id": "details",
                                    "label": "Details",
                                    "children": (
                                        {
                                            "kind": "text",
                                            "id": "dt-body",
                                            "content": "details",
                                        },
                                    ),
                                },
                            ),
                            "handlers": [
                                {
                                    "event": "tab_changed",
                                    "factory": "noop",
                                    "wrap": [
                                        {
                                            "decorator": "publish",
                                            "topics": ["tab_selected"],
                                        }
                                    ],
                                }
                            ],
                        },
                        {
                            "kind": "progress",
                            "id": "tab-progress",
                            "fraction": 0.0,
                            "label": "idle",
                        },
                    ),
                },
            ),
            target_element_id="switcher",
            interaction=InteractionExpectation(
                event_kind="tab_changed", value="details"
            ),
            publish=WirePublish.tab("tab_selected", tab_id="details"),
            react=(
                ReactPatch(element_id="tab-progress", field="fraction", value=1.0),
                ReactPatch(element_id="tab-progress", field="label", value="switched"),
            ),
            display_only_id="tab-progress",
            repush=PropAfterDispatch(
                element_id="switcher",
                field="active_tab",
                value="details",
                flipped=True,
            ),
        )

    @classmethod
    def tab_bar_button_progress(cls) -> Self:
        """A tab bar whose active tab's child publishes (the child-forwarding loop).

        The active tab holds a publishing ``button`` and a display-only
        ``progress``. The button — not the tab bar — is the injected target; it
        publishes ``ticket_opened``. This proves the tab bar forwards its child's
        remote wrap through the flattened tab children.
        """
        return cls(
            name="tab-bar-button-progress",
            scene_id="e2e-tab-child-scene",
            elements=(
                {
                    "kind": "tab_bar",
                    "id": "surface-tabs",
                    "active_tab": "main",
                    "tabs": (
                        {
                            "id": "main",
                            "label": "Main",
                            "children": (
                                {
                                    "kind": "button",
                                    "id": "open-ticket",
                                    "label": "Open ticket",
                                    "publish": ["ticket_opened"],
                                },
                                {
                                    "kind": "progress",
                                    "id": "tab-child-progress",
                                    "fraction": 0.0,
                                    "label": "idle",
                                },
                            ),
                        },
                    ),
                },
            ),
            target_element_id="open-ticket",
            interaction=InteractionExpectation(event_kind="button_clicked", value=True),
            publish=WirePublish.click("ticket_opened"),
            react=(
                ReactPatch(
                    element_id="tab-child-progress", field="fraction", value=1.0
                ),
                ReactPatch(
                    element_id="tab-child-progress", field="label", value="done"
                ),
            ),
            display_only_id="tab-child-progress",
            repush=PropAfterDispatch(
                element_id="open-ticket", field="label", value="Open ticket"
            ),
        )

    @classmethod
    def dialog_confirm_progress(cls) -> Self:
        """A dialog whose confirm mutates Hub state, beside a display-only leaf.

        Clicking the dialog's confirm button runs ``DialogModel.confirm`` on
        the Hub copy — recording confirmation and ``mark_removed`` — so the
        root-observer cascade drops the dialog from ``HubDisplay`` and the
        dispatch re-push carries the shrunken tree (the dialog is gone from
        the replica *before* the agent reacts). The confirm button also
        publishes ``ticket_confirmed``. The sibling progress survives the
        removal and carries the agent's reaction.
        """
        return cls(
            name="dialog-confirm-progress",
            scene_id="e2e-dialog-scene",
            elements=(
                {
                    "kind": "dialog",
                    "id": "confirm-dialog",
                    "title": "Confirm ticket",
                    "children": [
                        {
                            "kind": "button",
                            "id": "confirm-btn",
                            "label": "Confirm",
                            "click": "confirm",
                            "publish": ["ticket_confirmed"],
                        }
                    ],
                },
                {
                    "kind": "progress",
                    "id": "dlg-progress",
                    "fraction": 0.0,
                    "label": "idle",
                },
            ),
            target_element_id="confirm-btn",
            interaction=InteractionExpectation(event_kind="button_clicked", value=True),
            publish=WirePublish.click("ticket_confirmed"),
            react=(
                ReactPatch(element_id="dlg-progress", field="fraction", value=1.0),
                ReactPatch(element_id="dlg-progress", field="label", value="confirmed"),
            ),
            display_only_id="dlg-progress",
            repush=RemovedAfterDispatch("confirm-dialog"),
        )

    @classmethod
    def modal_dismiss_progress(cls) -> Self:
        """A modal whose user-close removes it from the Hub, beside a survivor leaf.

        The injected interaction is the modal's own ``modal_closed`` (value the
        modal's show generation) — a plain modal has no child button, so the
        modal itself is the target. On the Hub the built-in dismiss handler runs
        ``ModalModel.close`` -> ``mark_removed``; the root-observer cascade
        drops the modal from ``HubDisplay`` and the dispatch re-push carries
        the shrunken tree, so the modal is present before the close and absent
        after — and no resurrect follows. A wire ``handlers`` entry on the
        ``closed`` event publishes ``modal_dismissed``. The sibling progress
        survives the removal and carries the agent's reaction.
        """
        return cls(
            name="modal-dismiss-progress",
            scene_id="e2e-modal-scene",
            elements=(
                {
                    "kind": "modal",
                    "id": "dismiss-modal",
                    "title": "Confirm",
                    "open": True,
                    "children": (
                        {"kind": "text", "id": "modal-body", "content": "Dismiss me"},
                    ),
                    "handlers": [
                        {
                            "event": "closed",
                            "factory": "noop",
                            "wrap": [
                                {
                                    "decorator": "publish",
                                    "topics": ["modal_dismissed"],
                                }
                            ],
                        }
                    ],
                },
                {
                    "kind": "progress",
                    "id": "mdl-progress",
                    "fraction": 0.0,
                    "label": "idle",
                },
            ),
            target_element_id="dismiss-modal",
            interaction=InteractionExpectation(
                event_kind="modal_closed", value=None, value_is_generation=True
            ),
            publish=WirePublish.modal_close("modal_dismissed"),
            react=(
                ReactPatch(element_id="mdl-progress", field="fraction", value=1.0),
                ReactPatch(element_id="mdl-progress", field="label", value="dismissed"),
            ),
            display_only_id="mdl-progress",
            repush=RemovedAfterDispatch("dismiss-modal"),
        )

    @classmethod
    def dialog_dismiss_progress(cls) -> Self:
        """A dialog dismissed by its close button, beside a survivor leaf.

        The injected interaction is the dialog's own ``dialog_closed`` (value the
        dialog's show generation): the title-bar close button and Escape fire it,
        and no child button is involved. On the Hub the built-in dismiss handler
        runs ``DialogModel.close`` -> ``mark_removed``, the dispatch re-push
        carries the shrunken tree, and an app-wired handler publishes
        ``dialog_dismissed``. The sibling progress survives and carries the
        agent's reaction.
        """
        return cls(
            name="dialog-dismiss-progress",
            scene_id="e2e-dialog-dismiss-scene",
            elements=(
                {"kind": "dialog", "id": "dismiss-dialog", "title": "Confirm ticket"},
                {
                    "kind": "progress",
                    "id": "ddl-progress",
                    "fraction": 0.0,
                    "label": "idle",
                },
            ),
            target_element_id="dismiss-dialog",
            interaction=InteractionExpectation(
                event_kind="dialog_closed", value=None, value_is_generation=True
            ),
            publish=PayloadPublish(
                topic="dialog_dismissed", payload={"ticket_id": "T-7"}
            ),
            react=(
                ReactPatch(element_id="ddl-progress", field="fraction", value=1.0),
                ReactPatch(element_id="ddl-progress", field="label", value="dismissed"),
            ),
            display_only_id="ddl-progress",
            repush=RemovedAfterDispatch("dismiss-dialog"),
        )

    @classmethod
    def payload_button_progress(cls) -> Self:
        """A button whose Hub handler publishes a payload of the app's own design.

        The button carries no ``publish`` sugar; instead the agent wires a
        ``PublishingHandler`` that announces ``ticket_created`` with a ticket
        id through the real ``HubPublishSink``. The other half of the publish
        story from the wire declaration, which sends the interaction: here the
        subscriber is told what the click *meant*, not what it was. Scene state
        is untouched, so the dispatch re-push carries the button unchanged.
        """
        return cls(
            name="payload-button-progress",
            scene_id="e2e-payload-scene",
            elements=(
                {
                    "kind": "group",
                    "id": "pay-surface",
                    "layout": "rows",
                    "children": (
                        {
                            "kind": "button",
                            "id": "submit-btn",
                            "label": "Submit",
                        },
                        {
                            "kind": "progress",
                            "id": "pay-progress",
                            "fraction": 0.0,
                            "label": "idle",
                        },
                    ),
                },
            ),
            target_element_id="submit-btn",
            interaction=InteractionExpectation(event_kind="button_clicked", value=True),
            publish=PayloadPublish(
                topic="ticket_created", payload={"ticket_id": "T-42"}
            ),
            react=(
                ReactPatch(element_id="pay-progress", field="fraction", value=1.0),
                ReactPatch(element_id="pay-progress", field="label", value="created"),
            ),
            display_only_id="pay-progress",
            repush=PropAfterDispatch(
                element_id="submit-btn", field="label", value="Submit"
            ),
        )

    @classmethod
    def table_multi_select_progress(cls) -> Self:
        """A multi-select grid beside a display-only progress (the selection loop).

        The injected interaction is a range gesture firing ``row_selection_changed``
        with two ``row_ids`` plus an anchor — the only remote event whose payload is
        a mapping, so its ``from_wire`` parse is exercised for real. The built-in
        state-sync sets the Hub ``selected_row_ids`` ``{}``→``{a, c}``, so the
        dispatch re-push carries the mutated selection. A wire ``handlers`` entry
        publishes ``rows_opened``, and I3 reads the whole selection plus the anchor
        out of the delivered payload — the range gesture's proof that a set-valued
        event reaches a subscriber intact.
        """
        return cls(
            name="table-multi-select-progress",
            scene_id="e2e-table-scene",
            elements=(
                {
                    "kind": "group",
                    "id": "tbl-surface",
                    "layout": "rows",
                    "children": (
                        {
                            "kind": "table",
                            "id": "grid",
                            "columns": ("ID",),
                            "rows": (("a",), ("b",), ("c",)),
                            "selection_mode": "multi",
                            "handlers": [
                                {
                                    "event": "row_selection_changed",
                                    "factory": "noop",
                                    "wrap": [
                                        {
                                            "decorator": "publish",
                                            "topics": ["rows_opened"],
                                        }
                                    ],
                                }
                            ],
                        },
                        {
                            "kind": "progress",
                            "id": "tbl-progress",
                            "fraction": 0.0,
                            "label": "idle",
                        },
                    ),
                },
            ),
            target_element_id="grid",
            interaction=InteractionExpectation(
                event_kind="row_selection_changed",
                value={"row_ids": ["a", "c"], "anchor": "c"},
            ),
            publish=WirePublish.rows("rows_opened", row_ids=["a", "c"], anchor="c"),
            react=(
                ReactPatch(element_id="tbl-progress", field="fraction", value=1.0),
                ReactPatch(element_id="tbl-progress", field="label", value="opened"),
            ),
            display_only_id="tbl-progress",
            repush=PropAfterDispatch(
                element_id="grid",
                field="selected_row_ids",
                value=["a", "c"],
                flipped=True,
            ),
        )

    @classmethod
    def table_single_select_progress(cls) -> Self:
        """One row clicked in a single-select grid — the row-picks-an-action loop.

        This is the shape an app acts on a *row* with: the user clicks one row of
        a list and something happens to that row's subject. The published payload
        names it in ``anchor`` — the row the user just touched — which is why the
        anchor rides beside the selection set instead of being inferred from it.
        (vox's music player reads exactly this: the clicked album row's id.)
        """
        return cls(
            name="table-single-select-progress",
            scene_id="e2e-table-single-scene",
            elements=(
                {
                    "kind": "group",
                    "id": "one-surface",
                    "layout": "rows",
                    "children": (
                        {
                            "kind": "table",
                            "id": "albums",
                            "columns": ("Album",),
                            "rows": (("dawn",), ("dusk",), ("noon",)),
                            "selection_mode": "single",
                            "handlers": [
                                {
                                    "event": "row_selection_changed",
                                    "factory": "noop",
                                    "wrap": [
                                        {
                                            "decorator": "publish",
                                            "topics": ["album_chosen"],
                                        }
                                    ],
                                }
                            ],
                        },
                        {
                            "kind": "progress",
                            "id": "one-progress",
                            "fraction": 0.0,
                            "label": "idle",
                        },
                    ),
                },
            ),
            target_element_id="albums",
            interaction=InteractionExpectation(
                event_kind="row_selection_changed",
                value={"row_ids": ["dusk"], "anchor": "dusk"},
            ),
            publish=WirePublish.rows("album_chosen", row_ids=["dusk"], anchor="dusk"),
            react=(
                ReactPatch(element_id="one-progress", field="fraction", value=1.0),
                ReactPatch(element_id="one-progress", field="label", value="playing"),
            ),
            display_only_id="one-progress",
            repush=PropAfterDispatch(
                element_id="albums",
                field="selected_row_ids",
                value=["dusk"],
                flipped=True,
            ),
        )

    @classmethod
    def tree_node_select_progress(cls) -> Self:
        """A node clicked in a selectable tree — the node-picks-an-action loop.

        The published payload names the clicked node in ``node_id``, the stable id
        the agent acts on (the test file, the directory). The Hub marks it
        selected, which the re-push carries back.
        """
        return cls(
            name="tree-node-select-progress",
            scene_id="e2e-tree-scene",
            elements=(
                {
                    "kind": "group",
                    "id": "tree-surface",
                    "layout": "rows",
                    "children": (
                        {
                            "kind": "tree",
                            "id": "suite",
                            "selection_mode": "single",
                            "nodes": (
                                {
                                    "label": "tests",
                                    "id": "tests",
                                    "open": True,
                                    "children": (
                                        {"label": "test_a", "id": "tests/a"},
                                        {
                                            "label": "test_b",
                                            "id": "tests/b",
                                            "color": "#E5484D",
                                        },
                                    ),
                                },
                            ),
                            "handlers": [
                                {
                                    "event": "node_selected",
                                    "factory": "noop",
                                    "wrap": [
                                        {
                                            "decorator": "publish",
                                            "topics": ["node_chosen"],
                                        }
                                    ],
                                }
                            ],
                        },
                        {
                            "kind": "progress",
                            "id": "tree-progress",
                            "fraction": 0.0,
                            "label": "idle",
                        },
                    ),
                },
            ),
            target_element_id="suite",
            interaction=InteractionExpectation(
                event_kind="node_selected", value="tests/b"
            ),
            publish=WirePublish.node("node_chosen", node_id="tests/b"),
            react=(
                ReactPatch(element_id="tree-progress", field="fraction", value=1.0),
                ReactPatch(element_id="tree-progress", field="label", value="opening"),
            ),
            display_only_id="tree-progress",
            repush=PropAfterDispatch(
                element_id="suite",
                field="selected_node_ids",
                value=["tests/b"],
                flipped=True,
            ),
        )

    @classmethod
    def tree_node_toggle_progress(cls) -> Self:
        """A branch opened in a tree — the folder-opens-for-the-agent loop.

        The published payload names the branch in ``node_id`` and the ``open``
        state the toggle produced. The Hub records the branch's new state, which
        the re-push carries back.
        """
        return cls(
            name="tree-node-toggle-progress",
            scene_id="e2e-tree-toggle-scene",
            elements=(
                {
                    "kind": "group",
                    "id": "toggle-surface",
                    "layout": "rows",
                    "children": (
                        {
                            "kind": "tree",
                            "id": "files",
                            "nodes": (
                                {
                                    "label": "src",
                                    "id": "src",
                                    "open": False,
                                    "children": ({"label": "main", "id": "src/main"},),
                                },
                            ),
                            "handlers": [
                                {
                                    "event": "node_toggled",
                                    "factory": "noop",
                                    "wrap": [
                                        {
                                            "decorator": "publish",
                                            "topics": ["folder_toggled"],
                                        }
                                    ],
                                }
                            ],
                        },
                        {
                            "kind": "progress",
                            "id": "toggle-progress",
                            "fraction": 0.0,
                            "label": "idle",
                        },
                    ),
                },
            ),
            target_element_id="files",
            interaction=InteractionExpectation(
                event_kind="node_toggled",
                value={"node_id": "src", "open": True},
            ),
            publish=WirePublish.toggle("folder_toggled", node_id="src", open_=True),
            react=(
                ReactPatch(element_id="toggle-progress", field="fraction", value=1.0),
                ReactPatch(element_id="toggle-progress", field="label", value="opened"),
            ),
            display_only_id="toggle-progress",
            repush=PropAfterDispatch(
                element_id="files",
                field="nodes",
                value=[
                    {
                        "label": "src",
                        "id": "src",
                        "open": True,
                        "color": "",
                        "children_state": "loaded",
                        "children": [
                            {
                                "label": "main",
                                "id": "src/main",
                                "open": False,
                                "color": "",
                                "children_state": "loaded",
                                "children": [],
                            }
                        ],
                    }
                ],
                flipped=True,
            ),
        )

    @classmethod
    def markdown_link_progress(cls) -> Self:
        """A relative link clicked in a markdown block — the link-goes-to-agent loop.

        The published payload names the clicked ``href`` verbatim, the target the
        Display could not open itself. The block is unchanged by the dispatch.
        """
        return cls(
            name="markdown-link-progress",
            scene_id="e2e-markdown-scene",
            elements=(
                {
                    "kind": "group",
                    "id": "doc-surface",
                    "layout": "rows",
                    "children": (
                        {
                            "kind": "markdown",
                            "id": "doc",
                            "content": "[the readme](docs/README.md)",
                            "handlers": [
                                {
                                    "event": "link_clicked",
                                    "factory": "noop",
                                    "wrap": [
                                        {
                                            "decorator": "publish",
                                            "topics": ["link_followed"],
                                        }
                                    ],
                                }
                            ],
                        },
                        {
                            "kind": "progress",
                            "id": "doc-progress",
                            "fraction": 0.0,
                            "label": "idle",
                        },
                    ),
                },
            ),
            target_element_id="doc",
            interaction=InteractionExpectation(
                event_kind="link_clicked", value=MARKDOWN_LINK_HREF
            ),
            publish=WirePublish.link("link_followed", href=MARKDOWN_LINK_HREF),
            react=(
                ReactPatch(element_id="doc-progress", field="fraction", value=1.0),
                ReactPatch(element_id="doc-progress", field="label", value="opened"),
            ),
            display_only_id="doc-progress",
            repush=PropAfterDispatch(
                element_id="doc", field="content", value="[the readme](docs/README.md)"
            ),
        )

    @classmethod
    def draw_region_click_progress(cls) -> Self:
        """A named region clicked in a drawing — the picture-is-a-menu loop.

        The click crosses as ``region_selected``; the Hub accepts it only for the
        current showing and hands its handlers the region's name, which is the
        ``value`` the subscriber receives. The drawing is unchanged by the
        dispatch.
        """
        return cls(
            name="draw-region-click-progress",
            scene_id="e2e-draw-scene",
            elements=(
                {
                    "kind": "group",
                    "id": "map-surface",
                    "layout": "rows",
                    "children": (
                        {
                            "kind": "draw",
                            "id": "map",
                            "width": 200,
                            "height": 100,
                            "commands": (
                                {"cmd": "rect", "min": [0, 0], "max": [200, 50]},
                            ),
                            "regions": (
                                {
                                    "id": DRAW_CLICK_REGION,
                                    "min": [0, 0],
                                    "max": [200, 50],
                                },
                            ),
                            "handlers": [
                                {
                                    "event": "click",
                                    "factory": "noop",
                                    "wrap": [
                                        {
                                            "decorator": "publish",
                                            "topics": ["region_chosen"],
                                        }
                                    ],
                                }
                            ],
                        },
                        {
                            "kind": "progress",
                            "id": "map-progress",
                            "fraction": 0.0,
                            "label": "idle",
                        },
                    ),
                },
            ),
            target_element_id="map",
            interaction=InteractionExpectation(
                event_kind="region_selected",
                value=DRAW_CLICK_REGION,
                value_is_region=True,
            ),
            publish=WirePublish.value("region_chosen", value=DRAW_CLICK_REGION),
            react=(
                ReactPatch(element_id="map", field="tooltip", value="north chosen"),
                ReactPatch(element_id="map-progress", field="fraction", value=1.0),
            ),
            display_only_id="map-progress",
            repush=PropAfterDispatch(element_id="map", field="width", value=200),
        )

    @classmethod
    def tree_folder_open_loads_children(cls) -> Self:
        """A folder opened in a lazy tree — the user-opens, agent-lists loop.

        The ``src`` node is ``unloaded``: the agent has not listed it. Opening it
        crosses as ``node_toggled`` carrying the node and ``open: true``; the Hub
        records the open in the authoritative ``nodes`` and publishes the event
        with the node id, which is what the agent lists the directory by. The
        agent reacts by advancing a progress element.
        """
        return cls(
            name="tree-folder-open-loads-children",
            scene_id="e2e-files-scene",
            elements=(
                {
                    "kind": "group",
                    "id": "files-surface",
                    "layout": "rows",
                    "children": (
                        {
                            "kind": "tree",
                            "id": "files",
                            "nodes": (
                                {
                                    "label": "src",
                                    "id": "src",
                                    "children_state": "unloaded",
                                },
                                {"label": "README.md", "id": "README.md"},
                            ),
                            "handlers": [
                                {
                                    "event": "node_toggled",
                                    "factory": "noop",
                                    "wrap": [
                                        {
                                            "decorator": "publish",
                                            "topics": ["folder_toggled"],
                                        }
                                    ],
                                }
                            ],
                        },
                        {
                            "kind": "progress",
                            "id": "files-progress",
                            "fraction": 0.0,
                            "label": "idle",
                        },
                    ),
                },
            ),
            target_element_id="files",
            interaction=InteractionExpectation(
                event_kind="node_toggled",
                value={"node_id": "src", "open": True},
            ),
            publish=WirePublish.toggle("folder_toggled", node_id="src", open_=True),
            react=(
                ReactPatch(element_id="files-progress", field="fraction", value=1.0),
                ReactPatch(element_id="files-progress", field="label", value="listing"),
            ),
            display_only_id="files-progress",
            repush=PropAfterDispatch(
                element_id="files",
                field="nodes",
                value=[
                    {
                        "label": "src",
                        "id": "src",
                        "open": True,
                        "color": "",
                        "children_state": "unloaded",
                        "children": [],
                    },
                    {
                        "label": "README.md",
                        "id": "README.md",
                        "open": False,
                        "color": "",
                        "children_state": "loaded",
                        "children": [],
                    },
                ],
                flipped=True,
            ),
        )

    def wire_elements(self) -> list[dict[str, object]]:
        """Return a fresh mutable copy of the wire tree for ``show``.

        Deep-copies each mapping (and its nested ``children``) so a run
        never mutates the shared scenario literal — the wire decoder and
        the sugar canonicalizer both rewrite the dict they are handed.
        """
        return [self._deep_copy(elem) for elem in self.elements]

    def _deep_copy(self, elem: Mapping[str, object]) -> dict[str, object]:
        """Return a recursive plain-dict copy of one wire element."""
        return {key: self._copy_value(value) for key, value in elem.items()}

    def _copy_value(self, value: object) -> object:
        """Copy a wire value, recursing into child mappings and sequences."""
        if isinstance(value, Mapping):
            return self._deep_copy(value)
        if isinstance(value, (list, tuple)):
            return [self._copy_value(item) for item in value]
        return value


SCENARIOS: tuple[Scenario, ...] = (
    Scenario.group_button_progress(),
    Scenario.group_checkbox_progress(),
    Scenario.group_selectable_progress(),
    Scenario.group_input_text_progress(),
    Scenario.group_slider_progress(),
    Scenario.group_input_number_progress(),
    Scenario.group_color_picker_progress(),
    Scenario.group_combo_progress(),
    Scenario.group_radio_progress(),
    Scenario.collapsing_header_toggle_progress(),
    Scenario.collapsing_header_button_progress(),
    Scenario.tab_bar_change_progress(),
    Scenario.tab_bar_button_progress(),
    Scenario.table_multi_select_progress(),
    Scenario.table_single_select_progress(),
    Scenario.tree_node_select_progress(),
    Scenario.tree_node_toggle_progress(),
    Scenario.tree_folder_open_loads_children(),
    Scenario.markdown_link_progress(),
    Scenario.draw_region_click_progress(),
    Scenario.dialog_confirm_progress(),
    Scenario.modal_dismiss_progress(),
    Scenario.dialog_dismiss_progress(),
    Scenario.payload_button_progress(),
)
