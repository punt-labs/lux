"""Only the launch response carries the window's update credential."""

from punt_lux.wire.operations.scene_results import SceneShown


def test_cleared_patch_key_is_absent_from_the_wire() -> None:
    launched = SceneShown(scene_id="music", patch_key="one-use")
    assert SceneShown.model_validate_json(launched.model_dump_json()) == launched
    cleared = launched.model_copy(update={"patch_key": ""})
    assert "patch_key" not in cleared.model_dump()
    assert "patch_key" not in cleared.model_dump_json()
