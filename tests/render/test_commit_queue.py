"""CommitQueue — the model's in-flight queue: echo retires, window expects."""

from __future__ import annotations

from punt_lux.display.renderers.imgui.commit_queue import CommitQueue


class TestCommitQueue:
    def test_an_empty_queue_accepts_nothing(self) -> None:
        assert not CommitQueue((), "h").accepts("h")

    def test_accepts_a_queued_value_and_the_expected_value(self) -> None:
        queue = CommitQueue(("a", "b"), "h")
        assert queue.accepts("a")
        assert queue.accepts("h")

    def test_rejects_an_agent_override(self) -> None:
        assert not CommitQueue(("a",), "h").accepts("agent")

    def test_retire_drops_the_echoed_commit_and_every_older_one(self) -> None:
        queue = CommitQueue(("a", "b", "c"), "h").retire("b")
        assert queue.memento()[0] == ("c",)
        assert queue.memento()[1] == "b"

    def test_retire_of_the_expected_value_changes_nothing(self) -> None:
        queue = CommitQueue(("a",), "h")
        assert queue.retire("h").memento()[0] == ("a",)

    def test_retire_of_an_unmoved_hub_keeps_a_later_equal_commit(self) -> None:
        # The Hub is still on "h", which is also queued: it has not moved, so
        # nothing is retired.
        queue = CommitQueue(("a", "h"), "h")
        assert queue.retire("h").memento()[0] == ("a", "h")

    def test_retire_drops_the_first_position_of_a_repeated_value(self) -> None:
        queue = CommitQueue(("a", "b", "a"), "h").retire("a")
        assert queue.memento()[0] == ("b", "a")
        assert queue.memento()[1] == "a"

    def test_retiring_the_last_commit_empties_the_queue(self) -> None:
        assert not CommitQueue(("a",), "h").retire("a")

    def test_appended_keeps_order_and_expectation(self) -> None:
        queue = CommitQueue(("a",), "h").appended("b")
        assert (queue.memento(), queue.last) == ((("a", "b"), "h", 0, 0, False), "b")


class TestCommitQueueDrain:
    def test_a_fresh_queue_is_open(self) -> None:
        assert CommitQueue(("a",), "h").is_open

    def test_a_frame_on_the_shown_unmoved_value_adds_an_idle_frame(self) -> None:
        assert CommitQueue(("a",), "a").after_frame("a").memento()[2] == 1

    def test_a_frame_on_an_unmoved_value_counts_whatever_the_newest_commit(
        self,
    ) -> None:
        # The Hub is on "h" but the display shows "b": the window still drains, or
        # a dropped commit or a push taken for an echo would hold it open for ever.
        assert CommitQueue(("a", "b"), "h").after_frame("h").memento()[2] == 1

    def test_a_moved_hub_restarts_the_count(self) -> None:
        queue = CommitQueue(("a", "b"), "h", 5).after_frame("a")
        assert queue.memento() == (("b",), "a", 0, 0, False)

    def test_the_bound_closes_the_window(self) -> None:
        queue = CommitQueue(("a",), "a", CommitQueue.DRAIN_FRAMES - 1)
        assert not queue.after_frame("a").is_open

    def test_one_frame_short_of_the_bound_is_not_drained(self) -> None:
        queue = CommitQueue(("a",), "a", CommitQueue.DRAIN_FRAMES - 2)
        assert queue.after_frame("a").is_open

    def test_appending_a_commit_restarts_the_count(self) -> None:
        assert CommitQueue(("a",), "a", 7).appended("b").memento()[2] == 0


class TestCommitQueueMemento:
    def test_restoring_a_memento_gives_an_equal_queue(self) -> None:
        queue = CommitQueue(("a", "b"), "h", 3)
        assert CommitQueue.restored(queue.memento()).memento() == queue.memento()

    def test_a_restored_queue_keeps_its_idle_count(self) -> None:
        queue = CommitQueue.restored(
            (("a",), "a", CommitQueue.DRAIN_FRAMES - 1, 0, False)
        )
        assert not queue.after_frame("a").is_open


class TestBoundedQueue:
    def test_sustained_commits_with_no_echo_keep_only_the_newest(self) -> None:
        queue: CommitQueue[str] = CommitQueue((), "h")
        for n in range(CommitQueue.MAX_PENDING * 5):
            queue = queue.appended(f"v{n}")
        values = queue.memento()[0]
        assert len(values) == CommitQueue.MAX_PENDING
        assert values[-1] == f"v{CommitQueue.MAX_PENDING * 5 - 1}"

    def test_a_full_queue_replaces_the_newest_commit_and_keeps_older_ones(
        self,
    ) -> None:
        queue: CommitQueue[str] = CommitQueue((), "h")
        for n in range(CommitQueue.MAX_PENDING + 1):
            queue = queue.appended(f"v{n}")
        last = CommitQueue.MAX_PENDING
        expected = (
            *(f"v{n}" for n in range(CommitQueue.MAX_PENDING - 1)),
            f"v{last}",
        )
        assert queue.memento()[0] == expected

    def test_the_echo_of_the_oldest_commit_is_recognised_after_overflow(
        self,
    ) -> None:
        queue: CommitQueue[str] = CommitQueue((), "h")
        for n in range(CommitQueue.MAX_PENDING + 1):
            queue = queue.appended(f"v{n}")
        assert queue.accepts("v0")

    def test_a_queue_under_the_bound_keeps_every_commit(self) -> None:
        queue: CommitQueue[str] = CommitQueue((), "h").appended("a").appended("b")
        assert queue.memento()[0] == ("a", "b")


class TestDropNotice:
    @staticmethod
    def _full() -> CommitQueue[str]:
        queue: CommitQueue[str] = CommitQueue((), "h")
        for n in range(CommitQueue.MAX_PENDING):
            queue = queue.appended(f"v{n}")
        return queue

    def test_no_drop_gives_none(self) -> None:
        queue = CommitQueue((), "h")
        assert queue.drop_notice_for(queue.appended("a")) is None

    def test_the_first_drop_gives_the_unechoed_count(self) -> None:
        full = self._full()
        assert full.drop_notice_for(full.appended("x")) == CommitQueue.MAX_PENDING

    def test_a_second_drop_in_the_same_window_gives_none(self) -> None:
        first = self._full().appended("x")
        assert first.drop_notice_for(first.appended("y")) is None

    def test_a_new_window_announces_again(self) -> None:
        full = self._full()
        assert full.drop_notice_for(full.appended("x")) is not None
        fresh = self._full()
        assert fresh.drop_notice_for(fresh.appended("y")) is not None

    def test_retiring_and_idle_frames_keep_the_window_announced(self) -> None:
        dropped = self._full().appended("x")
        for later in (dropped.after_frame("h"), dropped.retire("v0")):
            assert later.drop_notice_for(later.appended("y")) is None

    def test_a_restored_queue_keeps_its_window_announced(self) -> None:
        dropped = self._full().appended("x")
        restored = CommitQueue.restored(dropped.memento())
        assert restored.drop_notice_for(restored.appended("y")) is None


class TestDrainNotice:
    def test_an_open_window_gives_none(self) -> None:
        queue = CommitQueue(("a",), "h", CommitQueue.DRAIN_FRAMES - 1)
        assert queue.drain_notice() is None

    def test_an_empty_queue_gives_none(self) -> None:
        assert CommitQueue((), "h", CommitQueue.DRAIN_FRAMES).drain_notice() is None

    def test_a_drained_window_gives_the_unechoed_count(self) -> None:
        queue = CommitQueue(("a", "b"), "h", CommitQueue.DRAIN_FRAMES)
        loss = queue.drain_notice()
        assert loss is not None
        assert loss.unechoed == 2

    def test_a_drained_window_reports_the_commits_replaced_at_the_bound(self) -> None:
        queue = CommitQueue(("a",), "h", CommitQueue.DRAIN_FRAMES, 3)
        loss = queue.drain_notice()
        assert loss is not None
        assert loss.replaced == 3

    def test_a_commit_equal_to_the_hub_value_is_no_loss(self) -> None:
        # Typing then deleting back to the original, or dragging a slider home:
        # the commit equals the Hub value, so no echo can come and nothing is lost.
        queue = CommitQueue((), 5.0).appended(5.0)
        for _ in range(CommitQueue.DRAIN_FRAMES):
            queue = queue.after_frame(5.0)
        assert queue.drain_notice() is None

    def test_only_commits_that_differ_from_the_hub_value_count(self) -> None:
        queue = CommitQueue(("h", "a"), "h", CommitQueue.DRAIN_FRAMES)
        loss = queue.drain_notice()
        assert loss is not None
        assert loss.unechoed == 1


class TestOverrideNotice:
    def test_a_hub_value_outside_the_queue_gives_the_unechoed_count(self) -> None:
        loss = CommitQueue(("a", "b"), "h").override_notice("agent")
        assert loss is not None
        assert loss.unechoed == 2

    def test_an_accepted_hub_value_gives_none(self) -> None:
        assert CommitQueue(("a",), "h").override_notice("a") is None

    def test_an_empty_queue_gives_none(self) -> None:
        assert CommitQueue((), "h").override_notice("agent") is None

    def test_it_reports_the_commits_replaced_at_the_bound(self) -> None:
        loss = CommitQueue(("a",), "h", 0, 2).override_notice("agent")
        assert loss is not None
        assert loss.replaced == 2

    def test_a_commit_equal_to_the_hub_value_is_no_loss(self) -> None:
        assert CommitQueue(("h",), "h").override_notice("agent") is None


class TestReplacedCommitsAreALossEvenWhenNothingDiffers:
    def test_a_drained_window_still_reports_the_replaced_commits(self) -> None:
        queue = CommitQueue(("h",), "h", CommitQueue.DRAIN_FRAMES, 3)
        loss = queue.drain_notice()
        assert loss is not None
        assert (loss.unechoed, loss.replaced) == (0, 3)

    def test_an_overridden_window_still_reports_the_replaced_commits(self) -> None:
        loss = CommitQueue(("h",), "h", 0, 2).override_notice("agent")
        assert loss is not None
        assert (loss.unechoed, loss.replaced) == (0, 2)


class TestAFullyEchoedWindowCarriesNoLoss:
    @staticmethod
    def _overflowed_then_fully_echoed() -> CommitQueue[str]:
        queue: CommitQueue[str] = CommitQueue((), "h")
        for n in range(CommitQueue.MAX_PENDING + 2):
            queue = queue.appended(f"v{n}")
        return queue.after_frame(f"v{CommitQueue.MAX_PENDING + 1}")

    def test_echoing_the_newest_commit_empties_the_queue(self) -> None:
        assert not self._overflowed_then_fully_echoed()

    def test_the_emptied_window_has_no_override_loss(self) -> None:
        newest = f"v{CommitQueue.MAX_PENDING + 1}"
        assert self._overflowed_then_fully_echoed().override_notice(newest) is None

    def test_the_emptied_window_has_no_drain_loss(self) -> None:
        queue = self._overflowed_then_fully_echoed()
        assert queue.drain_notice() is None

    def test_retiring_part_of_the_window_keeps_the_replaced_count(self) -> None:
        queue: CommitQueue[str] = CommitQueue((), "h")
        for n in range(CommitQueue.MAX_PENDING + 2):
            queue = queue.appended(f"v{n}")
        assert queue.retire("v0").memento()[3] == 2


class TestTheFirstDropCountsOnlyUnechoedCommits:
    def test_commits_equal_to_the_hub_value_are_not_counted(self) -> None:
        full = CommitQueue(("h",) * (CommitQueue.MAX_PENDING - 1) + ("x",), "h")
        assert full.drop_notice_for(full.appended("y")) == 1

    def test_the_count_matches_what_the_closing_window_reports(self) -> None:
        values = (("a", "h") * CommitQueue.MAX_PENDING)[: CommitQueue.MAX_PENDING]
        full = CommitQueue(values, "h")
        loss = full.appended("d").override_notice("agent")
        assert loss is not None
        notice = full.drop_notice_for(full.appended("d"))
        assert notice == loss.unechoed - 1  # "d" replaced the newest, unechoed

    def test_no_notice_when_every_pending_commit_equals_the_hub_value(self) -> None:
        queue: CommitQueue[str] = CommitQueue((), "orig")
        for _ in range(CommitQueue.MAX_PENDING):
            queue = queue.appended("orig")
        assert queue.drop_notice_for(queue.appended("x")) is None


class TestAHarmlessFirstDropKeepsTheNotice:
    @staticmethod
    def _full_of_hub_values() -> CommitQueue[str]:
        queue: CommitQueue[str] = CommitQueue((), "orig")
        for _ in range(CommitQueue.MAX_PENDING):
            queue = queue.appended("orig")
        return queue

    def test_the_first_drop_over_echoed_values_announces_nothing(self) -> None:
        full = self._full_of_hub_values()
        assert full.drop_notice_for(full.appended("a")) is None

    def test_a_later_drop_of_an_unechoed_commit_still_announces(self) -> None:
        after_harmless = self._full_of_hub_values().appended("a")
        notice = after_harmless.drop_notice_for(after_harmless.appended("b"))
        assert notice == 1

    def test_the_notice_comes_once_per_window(self) -> None:
        first = self._full_of_hub_values().appended("a").appended("b")
        assert first.drop_notice_for(first.appended("c")) is None

    def test_the_warned_flag_survives_a_memento_round_trip(self) -> None:
        warned = self._full_of_hub_values().appended("a").appended("b")
        restored = CommitQueue.restored(warned.memento())
        assert restored.drop_notice_for(restored.appended("c")) is None
