"""Only a user's gesture should take a passive report out of the dock."""

from punt_lux.display.replica.frame_book import FrameBook
from punt_lux.wire.model import SceneMessage


def test_passive_birth_and_user_choice() -> None:
    book = FrameBook()
    fid = "report-" + "0" * 32
    msg = SceneMessage(id=fid, frame_id=fid, elements=[])
    frame = book.ensure(msg, 3)
    assert frame.is_docked
    assert book.restore(fid)
    assert not book.ensure(msg, 4).is_docked
    frame.minimize()
    assert book.ensure(msg, 4).is_docked
    assert not book.ensure(
        SceneMessage(id="a", frame_id="owner\x1f" + fid, elements=[]), 3
    ).is_docked
