"""The popup lifecycle through real ImGui: who opens, who dismissed, who forgets.

One test per partition of ``docs/specs/popup_lifecycle_coverage.md``, driven through
the production ``RenderLoop`` with a real ``HubId`` and real input
(``tests/display/real_imgui_popups.py``). Each test states what the user and the
Display could observe: what paints, what ImGui's stack holds, and which closes
the Display queues for the Hub. Delivery to the Hub is asserted in
``tests/test_interaction_delivery.py``.
"""

from __future__ import annotations

from functools import partial
from typing import TYPE_CHECKING

import pytest

from punt_lux.display.live_context import LiveContext
from tests.display.real_imgui_popups import OTHER_HUB, RealImguiPopups

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator

_KINDS = ("modal", "dialog")


@pytest.fixture
def popups(monkeypatch: pytest.MonkeyPatch) -> Iterator[RealImguiPopups]:
    """A headless display that records the closes queued for the Hub."""
    display = RealImguiPopups(monkeypatch)
    yield display
    display.destroy()


def _show(
    popups: RealImguiPopups,
    kind: str,
    element_id: str,
    frame: str,
    generation: int = 0,
    hidden: bool = False,
) -> None:
    if kind == "modal":
        popups.show_modal(element_id, frame=frame, generation=generation, hidden=hidden)
    else:
        popups.show_dialog(
            element_id, frame=frame, generation=generation, hidden=hidden
        )


def _coherent(popups: RealImguiPopups, *element_ids: str) -> bool:
    """Whether ImGui holds exactly the popups the test sees painted."""
    return popups.stack_depth == sum(popups.rendered(e) for e in element_ids)


# -- H: Hub and removal operations -------------------------------------------


@pytest.mark.parametrize("kind", _KINDS)
def test_h1_a_removed_then_re_shown_popup_paints_without_a_close(
    popups: RealImguiPopups, kind: str
) -> None:
    _show(popups, kind, "p", "f")
    popups.frames(4)
    assert popups.painted("p")

    popups.remove_scene("f")
    popups.frames(2)
    _show(popups, kind, "p", "f")
    popups.frames(4)

    assert popups.painted("p")
    assert popups.closes == []


@pytest.mark.parametrize("kind", _KINDS)
def test_h5_a_replaced_scene_keeps_its_open_popup_painted(
    popups: RealImguiPopups, kind: str
) -> None:
    _show(popups, kind, "p", "f")
    popups.frames(4)

    _show(popups, kind, "p", "f")
    popups.frames(4)

    assert popups.painted("p")
    assert popups.closes == []


@pytest.mark.parametrize("kind", _KINDS)
def test_h6_a_dismissed_popup_the_hub_removed_paints_when_shown_again(
    popups: RealImguiPopups, kind: str
) -> None:
    _show(popups, kind, "p", "f")
    popups.frames(4)
    popups.click_close_button("p")
    assert popups.closes == ["p"]

    popups.remove_scene("f")
    popups.frames(2)
    _show(popups, kind, "p", "f")
    popups.frames(5)

    assert popups.painted("p")
    assert popups.closes == ["p"]


@pytest.mark.parametrize("kind", _KINDS)
def test_h7_a_repush_of_the_same_showing_while_a_close_is_in_flight_stays_shut(
    popups: RealImguiPopups, kind: str
) -> None:
    _show(popups, kind, "p", "f", generation=5)
    popups.frames(4)
    popups.click_close_button("p")

    _show(popups, kind, "p", "f", generation=5)  # the Hub has not handled the close
    popups.frames(5)

    assert not popups.painted("p")
    assert popups.close_generations == [5]

    popups.remove_scene("f")  # the Hub's answer to the close: it removed the popup
    popups.frames(2)
    _show(popups, kind, "p", "f", generation=6)
    popups.frames(4)

    assert popups.painted("p")
    assert popups.close_generations == [5]


@pytest.mark.parametrize("kind", _KINDS)
def test_h7b_a_new_showing_while_a_close_is_in_flight_opens_fresh(
    popups: RealImguiPopups, kind: str
) -> None:
    """The Hub drops the close of showing 5 and sends no answer: showing 6 paints."""
    _show(popups, kind, "p", "f", generation=5)
    popups.frames(4)
    popups.click_close_button("p")

    _show(popups, kind, "p", "f", generation=6)  # the agent showed it again
    popups.frames(5)

    assert popups.painted("p")
    assert popups.close_generations == [5]


@pytest.mark.parametrize("kind", _KINDS)
def test_h7d_a_new_showing_sent_closed_while_a_close_is_in_flight_stays_shut(
    popups: RealImguiPopups, kind: str
) -> None:
    _show(popups, kind, "p", "f", generation=5)
    popups.frames(4)
    popups.click_close_button("p")

    _show(popups, kind, "p", "f", generation=6, hidden=True)
    popups.frames(5)

    assert not popups.painted("p")
    assert popups.close_generations == [5]


@pytest.mark.parametrize("kind", _KINDS)
def test_h7e_a_popup_given_back_by_a_lost_close_opens_with_a_new_generation(
    popups: RealImguiPopups, kind: str
) -> None:
    _show(popups, kind, "p", "f", generation=5)
    popups.frames(4)
    popups.click_close_button("p")
    popups.lose_close(
        "f", "p", 5
    )  # the close never reached the Hub: the slot waits again

    _show(popups, kind, "p", "f", generation=6)
    popups.frames(5)

    assert popups.painted("p")
    assert popups.close_generations == [5]


@pytest.mark.parametrize("kind", _KINDS)
def test_h7c_the_new_showing_is_dismissed_by_its_own_close(
    popups: RealImguiPopups, kind: str
) -> None:
    _show(popups, kind, "p", "f", generation=5)
    popups.frames(4)
    popups.click_close_button("p")
    _show(popups, kind, "p", "f", generation=6)
    popups.frames(5)

    popups.click_close_button("p")

    assert popups.close_generations == [5, 6]


@pytest.mark.parametrize("kind", _KINDS)
def test_h8_a_dismissed_popup_removed_before_the_next_frame_owes_no_close(
    popups: RealImguiPopups, kind: str
) -> None:
    _show(popups, kind, "p", "f")
    popups.frames(4)

    popups.begin_dismiss("p")
    popups.remove_scene("f")
    popups.frames(3)

    assert popups.closes == []
    _show(popups, kind, "p", "f")
    popups.frames(4)
    assert popups.painted("p")


def test_h11_removing_a_scene_with_a_nested_modal_leaves_nothing_behind(
    popups: RealImguiPopups,
) -> None:
    popups.show_modal("a", frame="f", inside=popups.modal_spec("b"))
    popups.frames(5)
    assert popups.painted("a")
    assert popups.painted("b")

    popups.remove_scene("f")
    popups.frames(3)
    assert popups.stack_depth == 0

    popups.show_modal("a", frame="f", inside=popups.modal_spec("b"))
    popups.frames(5)
    assert popups.painted("a")
    assert popups.painted("b")
    assert popups.closes == []


# -- R: ImGui stack assumptions the design relies on -------------------------


@pytest.mark.parametrize("kind", _KINDS)
def test_r1_removing_an_open_popups_element_empties_imguis_stack(
    popups: RealImguiPopups, kind: str
) -> None:
    _show(popups, kind, "p", "f")
    popups.frames(4)
    assert popups.stack_depth == 1

    popups.remove_scene("f")
    popups.frames(2)

    assert popups.stack_depth == 0


def test_r3_opening_a_second_popup_at_one_level_closes_the_first(
    popups: RealImguiPopups,
) -> None:
    popups.show_modal("a", frame="fa")
    popups.frames(4)
    popups.show_modal("b", frame="fb")
    popups.frames(4)

    assert popups.stack_depth == 1


def test_r4_a_nested_popup_opens_one_level_over_its_parent(
    popups: RealImguiPopups,
) -> None:
    popups.show_modal("a", frame="f", inside=popups.modal_spec("b"))
    popups.frames(5)

    assert popups.stack_depth == 2


# -- C: two popups competing for a level -------------------------------------


@pytest.fixture(params=[("fa", "fb"), ("fb", "fa")], ids=["a-first", "b-first"])
def two_frames(
    request: pytest.FixtureRequest, popups: RealImguiPopups
) -> RealImguiPopups:
    """Reserve frames ``fa`` and ``fb`` in both render orders."""
    for frame in request.param:
        popups.show_text(frame)
    return popups


def test_c1_the_popup_shown_second_paints_and_the_first_waits(
    two_frames: RealImguiPopups,
) -> None:
    two_frames.show_modal("a", frame="fa")
    two_frames.frames(3)
    two_frames.show_modal("b", frame="fb")
    two_frames.frames(4)

    assert two_frames.painted("b")
    assert not two_frames.painted("a")
    assert two_frames.closes == []
    assert _coherent(two_frames, "a", "b")


def test_c3_dismissing_the_top_popup_reports_it_alone_and_resumes_the_other(
    two_frames: RealImguiPopups,
) -> None:
    two_frames.show_modal("a", frame="fa")
    two_frames.frames(3)
    two_frames.show_modal("b", frame="fb")
    two_frames.frames(4)

    two_frames.click_close_button("b")
    two_frames.frames(3)

    assert two_frames.closes == ["b"]
    assert two_frames.painted("a")
    assert _coherent(two_frames, "a", "b")


def test_c2_then_dismissing_the_second_reports_it_too(
    two_frames: RealImguiPopups,
) -> None:
    two_frames.show_modal("a", frame="fa")
    two_frames.frames(3)
    two_frames.show_modal("b", frame="fb")
    two_frames.frames(4)
    two_frames.click_close_button("b")
    two_frames.frames(3)

    two_frames.click_close_button("a")
    two_frames.frames(3)

    assert two_frames.closes == ["b", "a"]
    assert two_frames.stack_depth == 0


def test_c4_a_popup_the_hub_removes_while_it_covers_another_reports_nothing(
    two_frames: RealImguiPopups,
) -> None:
    two_frames.show_modal("a", frame="fa")
    two_frames.frames(3)
    two_frames.show_modal("b", frame="fb")
    two_frames.frames(4)

    two_frames.remove_scene("fb")
    two_frames.frames(4)

    assert two_frames.closes == []
    assert two_frames.painted("a")


def test_c5_two_popups_shown_in_one_gap_paint_the_later_one_and_wait_the_other(
    two_frames: RealImguiPopups,
) -> None:
    two_frames.show_modal("a", frame="fa")
    two_frames.show_modal("b", frame="fb")
    two_frames.frames(5)

    painted = [e for e in ("a", "b") if two_frames.painted(e)]
    assert len(painted) == 1
    assert two_frames.closes == []
    assert _coherent(two_frames, "a", "b")


def test_c6_when_the_level_frees_exactly_one_waiting_popup_paints(
    popups: RealImguiPopups,
) -> None:
    for frame in ("fa", "fb", "fc"):
        popups.show_text(frame)
    for element_id in ("a", "b", "c"):
        popups.show_modal(element_id, frame=f"f{element_id}")
        popups.frames(3)
    assert popups.painted("c")

    popups.click_close_button("c")
    popups.frames(4)

    assert popups.closes == ["c"]
    assert sum(popups.painted(e) for e in ("a", "b")) == 1
    assert _coherent(popups, "a", "b", "c")


# -- N: nesting --------------------------------------------------------------


def test_n1_dismissing_a_nested_modal_reports_it_and_keeps_the_parent(
    popups: RealImguiPopups,
) -> None:
    popups.show_modal("a", frame="f", inside=popups.modal_spec("b"))
    popups.frames(5)

    popups.click_close_button("b")
    popups.frames(3)

    assert popups.closes == ["b"]
    assert popups.painted("a")
    assert not popups.painted("b")

    popups.show_modal("a", frame="f")  # the Hub answers: the child is gone
    popups.frames(3)
    assert popups.painted("a")
    assert popups.closes == ["b"]


def test_n3_a_child_dismissed_in_the_same_gap_a_popup_displaces_its_parent(
    popups: RealImguiPopups,
) -> None:
    popups.show_text("fc")
    popups.show_modal("a", frame="f", inside=popups.modal_spec("b"))
    popups.frames(5)

    popups.begin_dismiss("b")
    popups.show_modal("c", frame="fc")
    popups.frames(3)

    assert popups.closes == ["b"]
    assert popups.painted("c")


def test_n4_a_parent_and_child_resume_together_when_the_popup_over_them_closes(
    popups: RealImguiPopups,
) -> None:
    popups.show_text("fc")
    popups.show_modal("a", frame="f", inside=popups.modal_spec("b"))
    popups.frames(5)
    popups.show_modal("c", frame="fc")
    popups.frames(4)
    assert not popups.painted("a")

    popups.click_close_button("c")
    popups.frames(5)

    assert popups.closes == ["c"]
    assert popups.painted("a")
    assert popups.painted("b")
    assert popups.stack_depth == 2


def test_n5_a_child_shown_under_a_waiting_parent_paints_only_after_the_parent(
    popups: RealImguiPopups,
) -> None:
    popups.show_text("fc")
    popups.show_modal("a", frame="f")
    popups.frames(4)
    popups.show_modal("c", frame="fc")
    popups.frames(4)

    popups.show_modal("a", frame="f", inside=popups.modal_spec("b"))
    popups.frames(4)
    assert not popups.painted("a")
    assert not popups.painted("b")
    assert popups.closes == []

    popups.click_close_button("c")
    popups.frames(5)

    assert popups.painted("a")
    assert popups.painted("b")


# -- K: dialog and modal together --------------------------------------------


def test_k1_a_modal_pushed_over_a_dialog_does_not_close_the_dialog(
    popups: RealImguiPopups,
) -> None:
    popups.show_dialog("d", frame="fd")
    popups.frames(4)
    popups.show_modal("m", frame="fm")
    popups.frames(5)

    assert popups.closes == []
    assert popups.painted("m")
    assert not popups.painted("d")


def test_k2_dismissing_that_modal_reports_it_and_resumes_the_dialog(
    popups: RealImguiPopups,
) -> None:
    popups.show_dialog("d", frame="fd")
    popups.frames(4)
    popups.show_modal("m", frame="fm")
    popups.frames(5)

    popups.click_close_button("m")
    popups.frames(3)

    assert popups.closes == ["m"]
    assert popups.painted("d")


def test_k3_a_dialog_pushed_over_a_modal_does_not_close_the_modal(
    popups: RealImguiPopups,
) -> None:
    popups.show_modal("m", frame="fm")
    popups.frames(4)
    popups.show_dialog("d", frame="fd")
    popups.frames(5)
    assert popups.closes == []
    assert popups.painted("d")

    popups.click_close_button("d")
    popups.frames(3)

    assert popups.closes == ["d"]
    assert popups.painted("m")


def test_k4_dismissing_a_dialog_reports_it_once(popups: RealImguiPopups) -> None:
    popups.show_dialog("d", frame="f")
    popups.frames(4)

    popups.click_close_button("d")
    popups.frames(3)

    assert popups.closes == ["d"]


@pytest.mark.parametrize("kind", _KINDS)
def test_k5_k6_escape_dismisses_a_popup_and_reports_it_once(
    popups: RealImguiPopups, kind: str
) -> None:
    _show(popups, kind, "p", "f")
    popups.frames(4)

    popups.press_escape()
    popups.frames(3)

    assert popups.closes == ["p"]


@pytest.mark.parametrize("kind", _KINDS)
def test_k7_a_popup_paints_by_its_second_frame(
    popups: RealImguiPopups, kind: str
) -> None:
    """ImGui hides a popup's first frame while it sizes itself; none is later."""
    _show(popups, kind, "p", "f")

    popups.frames(2)

    assert popups.painted("p")
    assert popups.closes == []


# -- S: state sequences and exactly-once -------------------------------------


@pytest.mark.parametrize("kind", _KINDS)
def test_s1_one_dismissal_is_one_close_over_many_frames(
    popups: RealImguiPopups, kind: str
) -> None:
    _show(popups, kind, "p", "f")
    popups.frames(4)

    popups.click_close_button("p")
    popups.frames(20)

    assert popups.closes == ["p"]
    assert not popups.painted("p")


@pytest.mark.parametrize("kind", _KINDS)
def test_s3_without_input_a_popup_is_painted_every_frame_and_never_closed(
    popups: RealImguiPopups, kind: str
) -> None:
    _show(popups, kind, "p", "f")
    popups.frames(3)

    for _ in range(100):
        popups.frames(1)
        assert popups.painted("p")

    assert popups.closes == []


@pytest.mark.parametrize("kind", _KINDS)
def test_s4_a_popup_the_hub_dropped_from_a_live_scene_paints_when_shown_again(
    popups: RealImguiPopups, kind: str
) -> None:
    _show(popups, kind, "p", "f")
    popups.frames(4)
    popups.click_close_button("p")

    popups.show_text("f")  # the scene stays; the popup element leaves it
    popups.frames(2)
    _show(popups, kind, "p", "f")
    popups.frames(5)

    assert popups.painted("p")
    assert popups.closes == ["p"]


@pytest.mark.parametrize("kind", _KINDS)
def test_s5_no_popup_latch_survives_in_widget_state(
    popups: RealImguiPopups, kind: str
) -> None:
    _show(popups, kind, "p", "f")
    popups.frames(4)
    popups.click_close_button("p")
    popups.remove_scene("f")
    popups.frames(2)

    keys = popups.widget_keys()

    assert not {k for k in keys if k.endswith(("__open", "__dismissed"))}


@pytest.mark.parametrize("kind", _KINDS)
def test_s6_a_title_change_on_an_open_popup_neither_closes_nor_hides_it(
    popups: RealImguiPopups, kind: str
) -> None:
    if kind == "modal":
        popups.show_modal("p", frame="f", title="One")
    else:
        popups.show_dialog("p", frame="f", title="One")
    popups.frames(4)

    if kind == "modal":
        popups.show_modal("p", frame="f", title="Two")
    else:
        popups.show_dialog("p", frame="f", title="Two")
    popups.frames(4)

    assert popups.painted("p")
    assert popups.closes == []
    assert LiveContext().open_popup_depth


# -- H: the remaining removal paths --------------------------------------------


@pytest.mark.parametrize("kind", _KINDS)
def test_h3_h4_a_disposed_frame_then_the_same_popup_shown_again_paints(
    popups: RealImguiPopups, kind: str
) -> None:
    _show(popups, kind, "p", "f")
    popups.frames(4)

    popups.dispose_frame("f")
    popups.frames(2)
    _show(popups, kind, "p", "f")
    popups.frames(4)

    assert popups.painted("p")
    assert popups.closes == []


@pytest.mark.parametrize("kind", _KINDS)
def test_h9_a_dismissed_popup_whose_frame_is_disposed_owes_no_close(
    popups: RealImguiPopups, kind: str
) -> None:
    _show(popups, kind, "p", "f")
    popups.frames(4)

    popups.begin_dismiss("p")
    popups.dispose_frame("f")
    popups.frames(3)

    assert popups.closes == []
    _show(popups, kind, "p", "f")
    popups.frames(4)
    assert popups.painted("p")


@pytest.mark.parametrize("kind", _KINDS)
def test_h10_a_popup_shown_again_after_a_dismissed_one_was_removed_stays_painted(
    popups: RealImguiPopups, kind: str
) -> None:
    """The Display half of a close arriving late: nothing here ends the new popup."""
    _show(popups, kind, "p", "f")
    popups.frames(4)
    popups.click_close_button("p")
    popups.remove_scene("f")
    popups.frames(2)

    _show(popups, kind, "p", "f")
    popups.frames(2)  # ImGui hides a popup's first frame while it sizes itself
    for _ in range(30):
        popups.frames(1)
        assert popups.painted("p")

    assert popups.closes == ["p"]


# -- N: the rest of nesting ----------------------------------------------------


def test_n2_a_click_on_a_parent_its_child_covers_dismisses_the_child_alone(
    popups: RealImguiPopups,
) -> None:
    """A modal child blocks its parent, so the parent is never dismissed through it."""
    popups.show_modal("a", frame="f", inside=popups.modal_spec("b"))
    popups.frames(5)

    popups.click_close_button("a")
    popups.frames(3)

    assert popups.closes == ["b"]
    assert popups.painted("a")


@pytest.mark.parametrize("order", [("fa", "fc"), ("fc", "fa")])
def test_n6_a_nested_popup_opens_over_its_own_parent_never_over_another(
    popups: RealImguiPopups, order: tuple[str, str]
) -> None:
    for frame in order:
        popups.show_text(frame)
    popups.show_modal("a", frame="fa", inside=popups.modal_spec("b"))
    popups.show_modal("c", frame="fc")
    popups.frames(6)

    assert popups.closes == []
    assert _coherent(popups, "a", "b", "c")
    if order[0] == "fa":  # c opens last and takes the level from a and its child
        assert popups.painted("c")
        assert not popups.painted("a")
        assert not popups.painted("b")
    else:  # a opens last, and b opens one level over a
        assert popups.painted("a")
        assert popups.painted("b")
        assert not popups.painted("c")


# -- S: progress, coherence and the rest of exactly-once ------------------------


@pytest.mark.parametrize("kind", _KINDS)
def test_s2_two_frames_without_an_answer_keep_the_popup_shut_and_one_close(
    popups: RealImguiPopups, kind: str
) -> None:
    _show(popups, kind, "p", "f")
    popups.frames(4)
    popups.click_close_button("p")

    popups.frames(2)

    assert not popups.painted("p")
    assert popups.closes == ["p"]


def test_s7_a_waiting_popup_paints_within_two_frames_of_its_level_freeing(
    two_frames: RealImguiPopups,
) -> None:
    two_frames.show_modal("a", frame="fa")
    two_frames.frames(3)
    two_frames.show_modal("b", frame="fb")
    two_frames.frames(3)
    two_frames.begin_dismiss("b")

    two_frames.frames(2)

    assert two_frames.painted("a")


def test_s8_imguis_stack_is_the_arbiters_shown_set_after_every_frame(
    popups: RealImguiPopups,
) -> None:
    for frame in ("fa", "fc", "fd"):
        popups.show_text(frame)
    # (step, settles) -- ImGui drops a removed scene's popups one frame late.
    steps: tuple[tuple[Callable[[], None], int], ...] = (
        (partial(popups.show_modal, "a", frame="fa", inside=popups.modal_spec("b")), 0),
        (partial(popups.show_modal, "c", frame="fc"), 0),
        (partial(popups.show_dialog, "d", frame="fd"), 0),
        (partial(popups.click_close_button, "d"), 0),
        (partial(popups.remove_scene, "fc"), 0),
        (partial(popups.remove_scene, "fa"), 1),
    )

    for step, settles in steps:
        step()
        for tick in range(4):
            popups.frames(1)
            if tick >= settles:
                assert popups.stack_depth == popups.shown_count


# -- T: delay and resurrection (the Display's half) -----------------------------


@pytest.mark.parametrize("kind", _KINDS)
def test_t5_clicking_where_a_dismissed_popup_was_reports_nothing_more(
    popups: RealImguiPopups, kind: str
) -> None:
    _show(popups, kind, "p", "f")
    popups.frames(4)
    popups.click_close_button("p")
    _show(popups, kind, "p", "f")  # a push queued before the Hub saw the close
    popups.frames(2)

    popups.click_close_button("p")

    assert popups.closes == ["p"]


@pytest.mark.parametrize("kind", _KINDS)
def test_t7_a_removal_followed_by_a_show_leaves_no_state_from_before(
    popups: RealImguiPopups, kind: str
) -> None:
    _show(popups, kind, "p", "f")
    popups.frames(4)
    popups.click_close_button("p")

    popups.remove_scene("f")
    _show(popups, kind, "p", "f")  # no frame ran between the two pushes
    popups.frames(4)

    assert popups.painted("p")
    assert popups.closes == ["p"]


def test_t6_a_modal_shown_again_with_a_new_generation_replaces_the_open_one(
    popups: RealImguiPopups,
) -> None:
    popups.show_modal("p", frame="f", generation=1)
    popups.frames(4)
    assert popups.painted("p")

    popups.show_modal("p", frame="f", generation=2)  # the Hub's re-show
    popups.frames(4)

    assert popups.painted("p")
    assert popups.closes == []


def test_a_close_names_the_generation_the_display_was_shown(
    popups: RealImguiPopups,
) -> None:
    popups.show_modal("p", frame="f", generation=1)
    popups.frames(3)
    popups.show_modal("p", frame="f", generation=2)
    popups.frames(3)

    popups.click_close_button("p")

    assert popups.close_generations == [2]


# -- P: producer paths ----------------------------------------------------------


def test_p1_a_modal_added_by_a_scene_update_has_the_same_lifecycle(
    popups: RealImguiPopups,
) -> None:
    popups.show_text("f")
    popups.frames(2)
    popups.show_text_and_modal("p", frame="f")  # scene_update adds the modal
    popups.frames(4)
    assert popups.painted("p")

    popups.click_close_button("p")
    assert popups.closes == ["p"]

    popups.show_text("f")  # the Hub's answer: the modal leaves the scene
    popups.frames(2)
    popups.show_text_and_modal("p", frame="f")
    popups.frames(4)

    assert popups.painted("p")
    assert popups.closes == ["p"]


def test_p2_an_applet_scene_removed_at_session_end_closes_nothing(
    popups: RealImguiPopups,
) -> None:
    popups.show_modal("p", frame="applet")
    popups.frames(4)

    popups.dispose_frame("applet")
    popups.frames(3)

    assert popups.closes == []
    assert popups.stack_depth == 0


def test_p3_a_restarted_display_paints_what_the_hub_pushes_again_without_closes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    first = RealImguiPopups(monkeypatch)
    first.show_modal("a", frame="f", inside=first.modal_spec("b"))
    first.frames(5)
    first.destroy()

    restarted = RealImguiPopups(monkeypatch)
    try:
        restarted.show_modal("a", frame="f", inside=restarted.modal_spec("b"))
        restarted.frames(5)

        assert restarted.painted("a")
        assert restarted.painted("b")
        assert restarted.closes == []
    finally:
        restarted.destroy()


def test_p4_the_same_element_id_from_two_hubs_keeps_independent_state(
    popups: RealImguiPopups,
) -> None:
    popups.show_text("f1")
    popups.show_text("f2")
    popups.show_modal("p", frame="f1")
    popups.frames(3)
    popups.show_modal("p", frame="f2", hub=OTHER_HUB)
    popups.frames(4)

    popups.click_close_button("p")  # dismisses the Other Hub's, shown last
    popups.frames(3)

    assert popups.closes == ["p"]
    assert popups.painted("p")  # the first Hub's popup resumes, unretired

    popups.click_close_button("p")
    assert popups.closes == ["p", "p"]


# -- the close the Display queues for the Hub ------------------------------------


@pytest.mark.parametrize("how", ["close_button", "escape"])
@pytest.mark.parametrize("kind", _KINDS)
def test_a_dismissal_queues_exactly_one_close_naming_its_showing_for_the_hub(
    popups: RealImguiPopups, kind: str, how: str
) -> None:
    """What the Display queues for delivery, not what the renderer says it sent.

    Delivery to the named Hub is asserted in ``tests/test_interaction_delivery.py``.
    """
    _show(popups, kind, "p", "f", generation=3)
    popups.frames(4)

    if how == "close_button":
        popups.click_close_button("p")
    else:
        popups.press_escape()
    popups.frames(3)

    closes = [e for e in popups.queued if e.event_kind == f"{kind}_closed"]
    assert [(e.element_id, e.scene_id, e.value) for e in closes] == [
        ("p", "scene-f", 3)
    ]
