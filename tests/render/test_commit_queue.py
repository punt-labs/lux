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
        assert (queue.memento(), queue.last) == ((("a", "b"), "h", 0), "b")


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
        assert queue.memento() == (("b",), "a", 0)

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
        queue = CommitQueue.restored((("a",), "a", CommitQueue.DRAIN_FRAMES - 1))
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
