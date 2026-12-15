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
        assert queue.values == ("c",)
        assert queue.expected == "b"

    def test_retire_of_the_expected_value_changes_nothing(self) -> None:
        queue = CommitQueue(("a",), "h")
        assert queue.retire("h").values == ("a",)

    def test_retire_of_an_unmoved_hub_keeps_a_later_equal_commit(self) -> None:
        # The Hub is still on "h", which is also queued: it has not moved, so
        # nothing is retired.
        queue = CommitQueue(("a", "h"), "h")
        assert queue.retire("h").values == ("a", "h")

    def test_retire_drops_the_first_position_of_a_repeated_value(self) -> None:
        queue = CommitQueue(("a", "b", "a"), "h").retire("a")
        assert queue.values == ("b", "a")
        assert queue.expected == "a"

    def test_retiring_the_last_commit_empties_the_queue(self) -> None:
        assert not CommitQueue(("a",), "h").retire("a")

    def test_appended_keeps_order_and_expectation(self) -> None:
        queue = CommitQueue(("a",), "h").appended("b")
        assert (queue.values, queue.expected, queue.last) == (("a", "b"), "h", "b")
