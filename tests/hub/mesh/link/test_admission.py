"""No two stores on a single host share a listener."""

from dataclasses import replace

import pytest

from punt_lux.hub.mesh.link import Peer
from punt_lux.hub.mesh.link.admission import Admission


def test_ambiguous_endpoint() -> None:
    local = Peer("a" * 32, "host.example", "127.0.0.1", 8443)
    other = replace(local, instance_id="b" * 32)
    initial = Admission(local, "layout", 1, (local,))
    with pytest.raises(ValueError):
        initial.snapshot("layout", 2, (local, other))
