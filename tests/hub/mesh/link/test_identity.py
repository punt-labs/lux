"""Use the same canonical persistent IDs as authenticated introductions."""

import pytest

from punt_lux.hub.mesh.link import Peer


@pytest.mark.parametrize("store", ["a", "a" * 31, "A" * 32, "g" * 32, "0" * 33])
def test_noncanonical_store(store: str) -> None:
    with pytest.raises(ValueError):
        Peer(store, "peer.example", "127.0.0.1", 8443)
