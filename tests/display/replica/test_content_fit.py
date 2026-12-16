"""``ContentFit`` -- a content-sized frame refits on a change until the user resizes."""

from __future__ import annotations

from punt_lux.display.replica.content_fit import ContentFit


def test_a_new_content_size_asks_for_a_refit() -> None:
    assert ContentFit().must_refit(100.0, user_resizing=False) is True


def test_the_same_content_size_asks_for_nothing() -> None:
    fit = ContentFit()
    fit.must_refit(100.0, user_resizing=False)

    assert fit.must_refit(100.0, user_resizing=False) is False


def test_a_changed_content_size_asks_again() -> None:
    fit = ContentFit()
    fit.must_refit(100.0, user_resizing=False)

    assert fit.must_refit(300.0, user_resizing=False) is True


def test_a_user_resize_stops_every_later_refit() -> None:
    fit = ContentFit()
    fit.must_refit(100.0, user_resizing=True)

    assert fit.must_refit(300.0, user_resizing=False) is False
    assert fit.is_user_sized is True


def test_a_frame_the_user_has_not_resized_is_not_user_sized() -> None:
    assert ContentFit().is_user_sized is False


def test_a_scrollbar_widens_the_frame_once() -> None:
    fit = ContentFit()

    assert fit.width_for_scrollbar(has_scrollbar=True, bar=14.0) == 14.0
    assert fit.width_for_scrollbar(has_scrollbar=True, bar=14.0) == 0.0


def test_the_scrollbar_leaving_gives_the_width_back() -> None:
    fit = ContentFit()
    fit.width_for_scrollbar(has_scrollbar=True, bar=14.0)

    assert fit.width_for_scrollbar(has_scrollbar=False, bar=14.0) == -14.0
