"""An offline Hub keeps only its own Display's complete introductions."""

from pathlib import Path

import pytest

from punt_lux.hub.mesh.roster_cache import RosterCache
from punt_lux.wire.mesh.roster import MeshPeer, MeshRoster


@pytest.mark.parametrize("bad", ["arbitrary", "F" * 32, "e" * 31, "f" * 33])
def test_cached_roster_rejects_invalid_store(tmp_path: Path, bad: str) -> None:
    peer = MeshPeer("a" * 32, "hub.example", "10.0.0.1", 8433)
    cache = RosterCache(tmp_path, "authority")
    cache.save(MeshRoster("layout", 1, (peer,)))
    path = next(tmp_path.glob("mesh-*.json"))
    path.write_text(
        path.read_text(encoding="utf-8").replace(peer.instance_id, bad),
        encoding="utf-8",
    )
    with pytest.raises(ValueError):
        cache.load("layout")


def test_offline_cache_scoped_and_monotone(tmp_path: Path) -> None:
    peer = MeshPeer("a" * 32, "hub.example", "10.0.0.1", 8433)
    first = MeshRoster("layout", 1, (peer,))
    cache = RosterCache(tmp_path, "authority")
    assert cache.load("layout") is None
    cache.save(first)
    assert RosterCache(tmp_path, "authority").load("layout") == first
    assert cache.load("other") is None
    assert RosterCache(tmp_path, "new").load("layout") is None
    assert "authority" in next(tmp_path.glob("mesh-*.json")).read_text(encoding="utf-8")
    removed = first.without(peer)
    cache.save(removed)
    cache.save(removed)
    with pytest.raises(ValueError):
        cache.save(first)
    with pytest.raises(ValueError):
        cache.save(MeshRoster("layout", 2, (peer,)))
    assert cache.load("layout") == removed
