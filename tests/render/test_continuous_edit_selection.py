"""ContinuousEditArbiter — the carrier-agnostic honour/defer/commit/echo flow.

The three render suites exercise the arbiter through each element's accessor;
this suite tests the shared control flow directly. A ``_SpyAccessor`` proves the
only two carrier-typed touches are ``read`` (the editing-branch buffer) and
``coerce`` (the committed return): every other branch — idle honour, the
commit-echo window, the commit-hub marker, forget-on-move, release — runs
through the untyped WidgetState slots and never calls the accessor.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Self, final

from punt_lux.display.renderers.imgui.commit_queue import CommitQueue
from punt_lux.display.renderers.imgui.continuous_edit_accessors import StrValueAccessor
from punt_lux.display.renderers.imgui.continuous_edit_selection import (
    ContinuousEditArbiter,
)
from punt_lux.display.replica.table_states import TableStates
from punt_lux.display.replica.widget_state import WidgetState

if TYPE_CHECKING:
    import pytest


@final
class _SpyAccessor:
    """Accessor that records which delegated touch fired, to pin the two seams."""

    reads: int
    coerces: int

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self.reads = 0
        self.coerces = 0
        return self

    def read(self, state: WidgetState, key: str, hub_value: str) -> str:
        self.reads += 1
        return state.get_str(key)

    def coerce(self, stored: object) -> str:
        self.coerces += 1
        return str(stored)


def _arb(state: WidgetState, element_id: str) -> ContinuousEditArbiter[str]:
    return ContinuousEditArbiter(state, element_id, StrValueAccessor())


class TestHonourDefer:
    def test_idle_honours_the_hub_value(self) -> None:
        assert _arb(WidgetState(TableStates()), "e").resolve("abc") == "abc"

    def test_idle_tracks_the_latest_hub_value(self) -> None:
        arb = _arb(WidgetState(TableStates()), "e")
        assert arb.resolve("abc") == "abc"
        assert arb.resolve("xyz") == "xyz"

    def test_editing_defers_to_the_buffer(self) -> None:
        arb = _arb(WidgetState(TableStates()), "e")
        arb.observe(edited=True, value="hel")
        assert arb.resolve("ZZZ") == "hel"

    def test_focus_without_edit_keeps_honouring(self) -> None:
        arb = _arb(WidgetState(TableStates()), "e")
        arb.observe(edited=False, value="abc")
        assert arb.resolve("xyz") == "xyz"

    def test_release_returns_to_honouring_the_hub(self) -> None:
        arb = _arb(WidgetState(TableStates()), "e")
        arb.observe(edited=True, value="draft")
        arb.release()
        assert arb.resolve("hub") == "hub"

    def test_slots_are_id_scoped(self) -> None:
        ws = WidgetState(TableStates())
        _arb(ws, "a").observe(edited=True, value="aaa")
        assert _arb(ws, "a").resolve("x") == "aaa"
        assert _arb(ws, "b").resolve("y") == "y"


class TestCommitEcho:
    def test_commit_is_honoured_until_the_hub_value_moves(self) -> None:
        arb = _arb(WidgetState(TableStates()), "e")
        arb.commit("hello", hub_value="")
        assert arb.resolve("") == "hello"
        assert arb.resolve("") == "hello"

    def test_commit_clears_once_the_hub_moves_off_the_commit_marker(self) -> None:
        arb = _arb(WidgetState(TableStates()), "e")
        arb.commit("hello", hub_value="")
        assert arb.resolve("hello") == "hello"  # echo landed: Hub == committed
        assert arb.resolve("other") == "other"  # record gone: honour the Hub

    def test_agent_override_off_the_marker_drops_the_committed_value(self) -> None:
        # The commit-hub marker is load-bearing: honour the commit only while the
        # Hub still reads the value observed at commit time, not "hub != committed".
        arb = _arb(WidgetState(TableStates()), "e")
        arb.commit("v1", hub_value="old")
        assert arb.resolve("old") == "v1"
        assert arb.resolve("v2") == "v2"

    def test_editing_wins_over_a_pending_commit(self) -> None:
        arb = _arb(WidgetState(TableStates()), "e")
        arb.commit("hello", hub_value="")
        arb.observe(edited=True, value="fresh")
        assert arb.resolve("") == "fresh"


class TestRemoval:
    def test_discard_for_clears_the_buffer_and_commit_echo(self) -> None:
        ws = WidgetState(TableStates())
        arb = _arb(ws, "e")
        arb.observe(edited=True, value="draft")
        arb.commit("draft", hub_value="")
        ws.discard_for("e")
        assert _arb(ws, "e").resolve("fresh") == "fresh"


class TestAccessorSeams:
    def test_only_the_editing_branch_calls_read(self) -> None:
        ws = WidgetState(TableStates())
        spy = _SpyAccessor()
        arb = ContinuousEditArbiter(ws, "e", spy)

        arb.resolve("idle")  # idle: no accessor touch
        assert (spy.reads, spy.coerces) == (0, 0)

        arb.observe(edited=True, value="buf")
        arb.resolve("ignored")  # editing: read fires, coerce does not
        assert (spy.reads, spy.coerces) == (1, 0)

    def test_only_the_committed_return_calls_coerce(self) -> None:
        ws = WidgetState(TableStates())
        spy = _SpyAccessor()
        arb = ContinuousEditArbiter(ws, "e", spy)
        arb.commit("done", hub_value="pre")

        arb.resolve("pre")  # commit-echo window: coerce fires, read does not
        assert (spy.reads, spy.coerces) == (0, 1)


class TestArbiterPipelinedCommits:
    """Several commits in flight: the display stays on the last committed value.

    Models ``HubEcho`` retiring the head of the in-flight queue in
    ``docs/specs/commit_on_idle_reconciliation.tex``: an echo of an earlier commit must
    not drop the optimistic value of a later one.
    """

    def test_intermediate_echo_keeps_the_last_committed_value(self) -> None:
        arb = _arb(WidgetState(TableStates()), "e")
        arb.commit("a", hub_value="")
        arb.commit("ab", hub_value="")  # second commit before the first echo
        assert arb.resolve("") == "ab"
        assert arb.resolve("a") == "ab"  # echo of the first commit lands

    def test_final_echo_settles_on_the_hub_value(self) -> None:
        arb = _arb(WidgetState(TableStates()), "e")
        arb.commit("a", hub_value="")
        arb.commit("ab", hub_value="")
        assert arb.resolve("ab") == "ab"
        assert arb.resolve("other") == "other"  # record forgotten once settled

    def test_coalesced_echo_retires_the_commits_it_skips(self) -> None:
        # HubEcho n? > 1: the Hub jumped to "ab", retiring "a" and "ab" together.
        ws = WidgetState(TableStates())
        arb = _arb(ws, "e")
        for value in ("a", "ab", "abc"):
            arb.commit(value, hub_value="")
        assert arb.resolve("ab") == "abc"  # "abc" is still in flight
        # Only "abc" is left: an echo that kept the skipped commits would leave
        # three here.
        assert ws.get(f"e{WidgetState.CONTINUOUS_EDIT_COMMITTED_SUFFIX}") == ("abc",)
        assert arb.resolve("abc") == "abc"  # last echo: settled
        assert arb.resolve("agent") == "agent"

    def test_the_window_settles_when_the_last_queued_value_echoes(self) -> None:
        # Commit "a" then "" before the echoes: after both land the record is
        # gone, so a later agent push to "a" is honoured, not masked as an echo.
        arb = _arb(WidgetState(TableStates()), "e")
        arb.commit("a", hub_value="")
        arb.commit("", hub_value="")
        assert arb.resolve("") == ""  # a frame before any echo: Hub unmoved
        assert arb.resolve("") == ""  # and another
        assert arb.resolve("a") == ""  # echo of "a": "" still in flight
        assert arb.resolve("") == ""  # echo of "": settled
        assert arb.resolve("a") == "a"  # agent push

    def test_an_unmoved_hub_value_also_queued_later_retires_nothing(self) -> None:
        # Type "a", "ab", then backspace to "a": queue ("a", "ab", "a").
        ws = WidgetState(TableStates())
        arb = _arb(ws, "e")
        key = f"e{WidgetState.CONTINUOUS_EDIT_COMMITTED_SUFFIX}"
        for value in ("a", "ab", "a"):
            arb.commit(value, hub_value="")
        assert arb.resolve("a") == "a"  # echo of the first "a"
        for _ in range(3):  # idle frames: the Hub is unmoved
            assert arb.resolve("a") == "a"
        assert ws.get(key) == ("ab", "a")  # nothing retired by a standing Hub
        assert arb.resolve("ab") == "a"  # the late "ab" echo does not show stale
        assert arb.resolve("a") == "a"  # last echo: settled
        assert ws.get(key) is None

    def test_a_commit_while_the_hub_stands_still_keeps_the_queue(self) -> None:
        # The same rule inside commit: the Hub value is also queued later.
        ws = WidgetState(TableStates())
        arb = _arb(ws, "e")
        key = f"e{WidgetState.CONTINUOUS_EDIT_COMMITTED_SUFFIX}"
        arb.commit("a", hub_value="")
        arb.commit("", hub_value="")
        arb.commit("c", hub_value="")  # Hub still "": unmoved, queue kept
        assert ws.get(key) == ("a", "", "c")

    def test_a_lagging_hub_does_not_grow_the_record_without_bound(self) -> None:
        ws = WidgetState(TableStates())
        key = f"e{WidgetState.CONTINUOUS_EDIT_COMMITTED_SUFFIX}"
        arb = _arb(ws, "e")
        for n in range(5):
            arb.commit(f"v{n}", hub_value="")
        assert len(ws.get(key)) == 5  # a lagging Hub: every commit is in flight
        arb.resolve("v4")  # the last echo retires every queued commit
        assert ws.get(key) is None

    def test_echoes_landing_during_editing_bound_the_record(self) -> None:
        # Commits keep arriving while the Hub echoes each one: commit retires
        # what the Hub has applied, so the record stays at one entry.
        ws = WidgetState(TableStates())
        key = f"e{WidgetState.CONTINUOUS_EDIT_COMMITTED_SUFFIX}"
        arb = _arb(ws, "e")
        hub = ""
        for n in range(6):
            arb.commit(f"v{n}", hub_value=hub)
            hub = f"v{n}"  # the Hub echoes it before the next commit
        assert len(ws.get(key)) <= 2

    def test_a_window_whose_last_echo_was_invisible_drains(self) -> None:
        # Commit "a" then "" and the Hub applies both before the next frame: every
        # frame reads "" == the expected value, so nothing is ever retired. The
        # window must still close, or a push of "a" minutes later is taken for the
        # queued echo and the field shows "" while the Hub holds "a".
        ws = WidgetState(TableStates())
        key = f"e{WidgetState.CONTINUOUS_EDIT_COMMITTED_SUFFIX}"
        arb = _arb(ws, "e")
        arb.commit("a", hub_value="")
        arb.commit("", hub_value="")
        for _ in range(CommitQueue.DRAIN_FRAMES - 1):
            assert arb.resolve("") == ""
        assert ws.get(key) == ("a", "")  # one frame short of the bound: still open
        assert arb.resolve("") == ""  # the bound: the window closes
        assert ws.get(key) is None
        assert arb.resolve("a") == "a"  # the agent push is shown

    def test_a_commit_the_hub_refuses_returns_to_the_hub_value_at_the_bound(
        self,
    ) -> None:
        # The Hub holds "orig" and never echoes "typed" (no handler, or it refuses
        # the edit), so the Hub value never moves. The field shows the optimistic
        # text only through the drain bound, then returns to the Hub's value
        # (D21: the Hub is authoritative).
        ws = WidgetState(TableStates())
        key = f"e{WidgetState.CONTINUOUS_EDIT_COMMITTED_SUFFIX}"
        arb = _arb(ws, "e")
        arb.commit("typed", hub_value="orig")
        arb.release()
        for _ in range(CommitQueue.DRAIN_FRAMES - 1):
            assert arb.resolve("orig") == "typed"  # inside the bound
        assert arb.resolve("orig") == "orig"  # the bound: the Hub's value returns
        assert ws.get(key) is None
        assert arb.resolve("orig") == "orig"  # and stays

    def test_a_repeated_value_stays_flicker_free_within_the_bound(self) -> None:
        # Type "a", "ab", backspace to "a": queue ("a", "ab", "a"). The late "ab"
        # echo arrives after many idle frames but inside the bound.
        ws = WidgetState(TableStates())
        key = f"e{WidgetState.CONTINUOUS_EDIT_COMMITTED_SUFFIX}"
        arb = _arb(ws, "e")
        for value in ("a", "ab", "a"):
            arb.commit(value, hub_value="")
        assert arb.resolve("a") == "a"  # first echo
        for _ in range(CommitQueue.DRAIN_FRAMES - 2):
            assert arb.resolve("a") == "a"  # idle frames, inside the bound
        assert ws.get(key) == ("ab", "a")
        assert arb.resolve("ab") == "a"  # the late echo: no stale flicker
        assert arb.resolve("a") == "a"
        assert ws.get(key) is None

    def test_commit_value_equal_to_the_hub_drains_after_the_bound(self) -> None:
        # BOUNDARY commit(x, hub=x): the echo is invisible, so the window drains
        # on idle frames and a later push is honoured.
        ws = WidgetState(TableStates())
        key = f"e{WidgetState.CONTINUOUS_EDIT_COMMITTED_SUFFIX}"
        arb = _arb(ws, "e")
        arb.commit("same", hub_value="same")
        for _ in range(CommitQueue.DRAIN_FRAMES - 1):
            assert arb.resolve("same") == "same"
        assert ws.get(key) == ("same",)
        assert arb.resolve("same") == "same"
        assert ws.get(key) is None

    def test_a_push_back_to_the_expected_value_drains_the_window(self) -> None:
        # The Hub is on "". The user commits "a", the Hub applies it, and the agent
        # pushes "" back before any frame reads "a". Every frame reads the expected
        # "" while the newest commit is "a": the Hub is off the newest commit, yet
        # the window must still drain.
        ws = WidgetState(TableStates())
        key = f"e{WidgetState.CONTINUOUS_EDIT_COMMITTED_SUFFIX}"
        arb = _arb(ws, "e")
        arb.commit("a", hub_value="")
        for _ in range(CommitQueue.DRAIN_FRAMES - 1):
            assert arb.resolve("") == "a"
        assert ws.get(key) == ("a",)
        assert arb.resolve("") == ""  # the bound: the Hub's value is shown
        assert ws.get(key) is None

    def test_a_push_taken_for_an_echo_does_not_hold_the_window_open(self) -> None:
        # The Hub is on "". The user types "a", then clears the box: ("a", "").
        # The Hub applies both, and an agent pushes "a" inside the bound; the
        # frame takes it for the echo of "a". The Hub then stays on "a" while the
        # newest commit is "", so the window must still drain.
        ws = WidgetState(TableStates())
        key = f"e{WidgetState.CONTINUOUS_EDIT_COMMITTED_SUFFIX}"
        arb = _arb(ws, "e")
        arb.commit("a", hub_value="")
        arb.commit("", hub_value="")
        assert arb.resolve("a") == ""  # taken for the echo of "a"
        for _ in range(CommitQueue.DRAIN_FRAMES - 1):
            assert arb.resolve("a") == ""  # idle frames, still inside the bound
        assert ws.get(key) == ("",)
        assert arb.resolve("a") == "a"  # the bound: the Hub's value is shown
        assert ws.get(key) is None

    def test_a_retirement_restarts_the_idle_count(self) -> None:
        # Commit a, b, c; the Hub echoes "a" and then idles on it for all but one
        # frame of the bound. The echo of "b" retires a commit and restarts the
        # count, so a further DRAIN_FRAMES - 2 idle frames leave the window open.
        ws = WidgetState(TableStates())
        key = f"e{WidgetState.CONTINUOUS_EDIT_COMMITTED_SUFFIX}"
        arb = _arb(ws, "e")
        for value in ("a", "b", "c"):
            arb.commit(value, hub_value="")
        assert arb.resolve("a") == "c"  # the echo of "a"
        for _ in range(CommitQueue.DRAIN_FRAMES - 1):
            assert arb.resolve("a") == "c"  # idle: the Hub is unmoved on "a"
        assert ws.get(key) == ("b", "c")
        assert arb.resolve("b") == "c"  # retires "b": the count restarts
        for _ in range(CommitQueue.DRAIN_FRAMES - 2):
            assert arb.resolve("b") == "c"  # idle again, inside the new bound
        assert ws.get(key) == ("c",)

    def test_a_commit_restarts_the_idle_count(self) -> None:
        # Commit a, b; the Hub echoes "a" and idles on it for all but one frame
        # of the bound. A new commit restarts the count, so a further
        # DRAIN_FRAMES - 2 idle frames leave the window open.
        ws = WidgetState(TableStates())
        key = f"e{WidgetState.CONTINUOUS_EDIT_COMMITTED_SUFFIX}"
        arb = _arb(ws, "e")
        arb.commit("a", hub_value="")
        arb.commit("b", hub_value="")
        assert arb.resolve("a") == "b"  # the echo of "a"
        for _ in range(CommitQueue.DRAIN_FRAMES - 1):
            assert arb.resolve("a") == "b"  # idle: the Hub is unmoved on "a"
        arb.commit("c", hub_value="a")  # a new commit: the count restarts
        for _ in range(CommitQueue.DRAIN_FRAMES - 2):
            assert arb.resolve("a") == "c"  # idle again, inside the new bound
        assert ws.get(key) == ("b", "c")

    def test_agent_override_between_commits_is_honoured(self) -> None:
        arb = _arb(WidgetState(TableStates()), "e")
        arb.commit("a", hub_value="")
        arb.commit("ab", hub_value="")
        assert arb.resolve("agent") == "agent"  # a value we never committed

    def test_commit_after_the_echo_landed_while_editing_starts_a_fresh_window(
        self,
    ) -> None:
        arb = _arb(WidgetState(TableStates()), "e")
        arb.commit("a", hub_value="")
        arb.observe(edited=True, value="ab")  # editing: resolve never ran
        arb.commit("ab", hub_value="a")  # Hub already echoed "a"
        arb.release()  # blur
        assert arb.resolve("a") == "ab"
        assert arb.resolve("ab") == "ab"
        assert arb.resolve("x") == "x"


class TestSustainedCommitsWithNoEcho:
    def test_the_stored_queue_is_bounded_and_the_newest_is_honoured(self) -> None:
        ws = WidgetState(TableStates())
        arbiter = ContinuousEditArbiter(ws, "e", StrValueAccessor())
        total = CommitQueue.MAX_PENDING * 5
        for n in range(total):
            arbiter.observe(edited=True, value=f"v{n}")
            arbiter.commit(f"v{n}", "hub")
        stored = ws.get(f"e{WidgetState.CONTINUOUS_EDIT_COMMITTED_SUFFIX}")
        assert len(stored) == CommitQueue.MAX_PENDING
        arbiter.release()
        assert arbiter.resolve("hub") == f"v{total - 1}"

    def test_every_echo_after_overflow_shows_the_exact_sequence(self) -> None:
        ws = WidgetState(TableStates())
        arbiter = ContinuousEditArbiter(ws, "e", StrValueAccessor())
        total = CommitQueue.MAX_PENDING + 1
        for n in range(total):
            arbiter.observe(edited=True, value=f"v{n}")
            arbiter.commit(f"v{n}", "hub")
        arbiter.release()
        newest = f"v{total - 1}"
        replaced = f"v{total - 2}"
        # The Hub echoes every commit in order. The replaced commit (v7) was
        # already sent, so its echo is no longer queued: the window closes and
        # the field shows v7 for one frame before the echo of the newest commit.
        shown = [arbiter.resolve(f"v{n}") for n in range(total)]
        expected = [newest] * (total - 2) + [replaced, newest]
        assert shown == expected

    def test_the_unsent_edit_buffer_survives_the_bound(self) -> None:
        ws = WidgetState(TableStates())
        arbiter = ContinuousEditArbiter(ws, "e", StrValueAccessor())
        for n in range(CommitQueue.MAX_PENDING * 2):
            arbiter.commit(f"v{n}", "hub")
        arbiter.observe(edited=True, value="typing")
        assert arbiter.resolve("hub") == "typing"


class TestOverflowIsLoggedOncePerWindow:
    def _commit_through_overflow(
        self, arbiter: ContinuousEditArbiter[str], count: int
    ) -> None:
        for n in range(count):
            arbiter.observe(edited=True, value=f"v{n}")
            arbiter.commit(f"v{n}", "hub")

    def test_the_first_replacement_logs_the_element_and_the_unechoed_count(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        arbiter = ContinuousEditArbiter(
            WidgetState(TableStates()), "elem", StrValueAccessor()
        )
        with caplog.at_level(logging.WARNING):
            self._commit_through_overflow(arbiter, CommitQueue.MAX_PENDING + 1)
        messages = [r.getMessage() for r in caplog.records]
        assert len(messages) == 1
        assert "elem" in messages[0]
        assert str(CommitQueue.MAX_PENDING) in messages[0]

    def test_a_window_logs_only_once_however_many_commits_overflow(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        arbiter = ContinuousEditArbiter(
            WidgetState(TableStates()), "elem", StrValueAccessor()
        )
        with caplog.at_level(logging.WARNING):
            self._commit_through_overflow(arbiter, CommitQueue.MAX_PENDING * 5)
        assert len(caplog.records) == 1

    def test_a_commit_under_the_bound_logs_nothing(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        arbiter = ContinuousEditArbiter(
            WidgetState(TableStates()), "elem", StrValueAccessor()
        )
        with caplog.at_level(logging.WARNING):
            self._commit_through_overflow(arbiter, CommitQueue.MAX_PENDING)
        assert caplog.records == []


class TestDrainIsLoggedOnce:
    def _arbiter_with_unechoed_commit(self) -> ContinuousEditArbiter[str]:
        arbiter = ContinuousEditArbiter(
            WidgetState(TableStates()), "elem", StrValueAccessor()
        )
        arbiter.observe(edited=True, value="mine")
        arbiter.commit("mine", "hub")
        arbiter.release()
        return arbiter

    def test_the_drain_logs_the_element_and_the_dropped_value_once(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        arbiter = self._arbiter_with_unechoed_commit()
        with caplog.at_level(logging.WARNING):
            for _ in range(CommitQueue.DRAIN_FRAMES + 5):
                arbiter.resolve("hub")
        messages = [r.getMessage() for r in caplog.records]
        assert len(messages) == 1
        assert "elem" in messages[0]
        assert "mine" not in messages[0]

    def test_no_log_before_the_window_drains(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        arbiter = self._arbiter_with_unechoed_commit()
        with caplog.at_level(logging.WARNING):
            for _ in range(CommitQueue.DRAIN_FRAMES - 1):
                arbiter.resolve("hub")
        assert caplog.records == []

    def test_an_echo_that_retires_the_commit_logs_nothing(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        arbiter = self._arbiter_with_unechoed_commit()
        with caplog.at_level(logging.WARNING):
            arbiter.resolve("mine")
            arbiter.resolve("mine")
        assert caplog.records == []


class TestHubValueOutsideTheQueueIsLogged:
    def _committed(self) -> tuple[WidgetState, ContinuousEditArbiter[str]]:
        ws = WidgetState(TableStates())
        arbiter = ContinuousEditArbiter(ws, "elem", StrValueAccessor())
        arbiter.observe(edited=True, value="mine")
        arbiter.commit("mine", "hub")
        arbiter.release()
        return ws, arbiter

    def test_resolve_logs_the_unechoed_commits_an_agent_value_drops(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        _, arbiter = self._committed()
        with caplog.at_level(logging.WARNING):
            assert arbiter.resolve("agent") == "agent"
        messages = [r.getMessage() for r in caplog.records]
        assert len(messages) == 1
        assert "elem" in messages[0]
        assert "outside the queue" in messages[0]
        assert "1 commits not echoed" in messages[0]
        assert "mine" not in messages[0]

    def test_a_commit_after_an_agent_value_logs_the_commits_it_replaces(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        _, arbiter = self._committed()
        arbiter.observe(edited=True, value="next")
        with caplog.at_level(logging.WARNING):
            arbiter.commit("next", "agent")
        messages = [r.getMessage() for r in caplog.records]
        assert len(messages) == 1
        assert "outside the queue" in messages[0]

    def test_an_echo_of_a_queued_commit_logs_nothing(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        _, arbiter = self._committed()
        with caplog.at_level(logging.WARNING):
            arbiter.resolve("mine")
        assert caplog.records == []

    def test_a_second_window_logs_its_own_warning(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        _, arbiter = self._committed()
        with caplog.at_level(logging.WARNING):
            arbiter.resolve("agent")
            arbiter.observe(edited=True, value="again")
            arbiter.commit("again", "agent")
            arbiter.release()
            arbiter.resolve("agent2")
        assert len(caplog.records) == 2

    def test_the_log_reports_the_commits_replaced_at_the_bound(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        ws = WidgetState(TableStates())
        arbiter = ContinuousEditArbiter(ws, "elem", StrValueAccessor())
        for n in range(CommitQueue.MAX_PENDING + 2):
            arbiter.observe(edited=True, value=f"v{n}")
            arbiter.commit(f"v{n}", "hub")
        arbiter.release()
        caplog.clear()
        with caplog.at_level(logging.WARNING):
            arbiter.resolve("agent")
        assert "2 replaced at the bound" in caplog.records[-1].getMessage()


class TestAFullyEchoedWindowDoesNotLeakItsReplacedCount:
    def test_a_commit_after_a_fully_echoed_overflow_reports_no_stale_replacements(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        arbiter = ContinuousEditArbiter(
            WidgetState(TableStates()), "elem", StrValueAccessor()
        )
        total = CommitQueue.MAX_PENDING + 2
        for n in range(total):
            arbiter.observe(edited=True, value=f"v{n}")
            arbiter.commit(f"v{n}", "hub")
        arbiter.release()
        newest = f"v{total - 1}"
        arbiter.observe(edited=True, value="next")
        arbiter.commit("next", newest)  # the Hub echoed the newest commit
        arbiter.release()
        with caplog.at_level(logging.WARNING):
            arbiter.resolve("agent")
        assert "0 replaced at the bound" in caplog.records[-1].getMessage()

    def test_resolving_the_echo_of_the_newest_commit_logs_nothing(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        arbiter = ContinuousEditArbiter(
            WidgetState(TableStates()), "elem", StrValueAccessor()
        )
        total = CommitQueue.MAX_PENDING + 2
        for n in range(total):
            arbiter.observe(edited=True, value=f"v{n}")
            arbiter.commit(f"v{n}", "hub")
        arbiter.release()
        caplog.clear()
        with caplog.at_level(logging.WARNING):
            arbiter.resolve(f"v{total - 1}")
        assert caplog.records == []
