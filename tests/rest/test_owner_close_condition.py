"""A cleanup condition can restrict an ordinary write, never authorize one."""

from __future__ import annotations

from urllib.parse import quote

import pytest

from punt_lux.wire.model.frame_generation import FrameGeneration
from punt_lux.wire.model.messages.end_notices import OwedEnd
from tests.rest._fakes import make_client


@pytest.mark.parametrize("operation", ["remove", "clear"])
def test_condition_checks_frame_and_boot_before_cleanup(operation: str) -> None:
    frame = "player % café"
    with make_client() as client:
        response = client.put(
            "/scenes/song",
            json={
                "scene_id": "song",
                "frame": {"frame_id": frame},
                "elements": [{"kind": "text", "id": "title", "content": "Playing"}],
            },
        )
        assert response.is_success, response.text
        generation = FrameGeneration.model_validate(response.json()["frame_generation"])
        current = OwedEnd(frame_id=frame, generation=generation)
        header = current.to_headers()[OwedEnd.HEADER]
        assert header.isascii() and OwedEnd.from_header(header) == current

        def clean(*values: str) -> int:
            headers = [(OwedEnd.HEADER, value) for value in values]
            if operation == "clear":
                return client.delete("/scenes/song", headers=headers).status_code
            path = f"/display/frames/{quote(frame, safe='')}/remove"
            return client.post(path, headers=headers).status_code

        assert clean("") == 422
        assert clean("{bad") == 422
        assert clean(header, header) == 422
        other = OwedEnd(frame_id="other", generation=generation)
        assert clean(other.to_headers()[OwedEnd.HEADER]) == 404
        previous = FrameGeneration(boot="previous", serial=generation.serial)
        stale = OwedEnd(frame_id=frame, generation=previous)
        assert clean(stale.to_headers()[OwedEnd.HEADER]) == 404
        assert clean(header) == 200
