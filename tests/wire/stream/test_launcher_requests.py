"""Keep menu placement and callback identity through terminal control replies."""

import pytest

from punt_lux.wire.stream.control_fields import ControlError
from punt_lux.wire.stream.launcher_requests import LauncherListing
from punt_lux.wire.stream.reply_envelope import ReplyEnvelope


def test_project_listing_round_trip_preserves_keys_and_charges_path_bytes() -> None:
    names = ("Git", "Git", "lux", "lux", "Added")
    listing = LauncherListing(
        names,
        added_count=1,
        folders=("", "", "Git", "Docs"),
        projects=("/work/lux", "/work/biff"),
    )
    sent = listing.to_result()
    assert sent["projects"] == ["/work/lux", "/work/biff"]
    received = LauncherListing.from_result(sent)
    assert received == listing
    assert received.project(2) == received.folder(4) == ""
    assert len({received.key(i) for i in range(len(names))}) == len(names)
    assert received.listed_size > LauncherListing(names).listed_size
    assert ReplyEnvelope.encode({"id": 2, "ok": True, "result": sent})


@pytest.mark.parametrize("projects", [None, [1], ["relative"], ["/a", "/b"]])
def test_invalid_project_list_is_refused(projects: object) -> None:
    sent = LauncherListing(("Git",)).to_result()
    sent["projects"] = projects
    with pytest.raises(ControlError, match="project"):
        LauncherListing.from_result(sent)


def test_program_cannot_claim_a_project_and_a_folder() -> None:
    sent = LauncherListing(
        ("Git",), folders=("Tools",), projects=("/work/lux",)
    ).to_result()
    with pytest.raises(ControlError, match="folder"):
        LauncherListing.from_result(sent)
