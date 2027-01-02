"""A press on an old showing cannot close a new frame of the same name."""

from __future__ import annotations

from punt_lux.hub.frame_close_policy import FrameClosePolicy
from punt_lux.hub.frame_end_outcome import FrameEndRefused
from punt_lux.hub.frame_generations import FrameGenerations
from punt_lux.hub.scene_presentation import ScenePresentationRegistry
from punt_lux.wire.model.ids import SceneId
from punt_lux.wire.model.scene_presentation import ScenePresentation
from tests.wire.model.held_scenes import HeldScenes


def test_only_presses_on_the_current_generation_are_accepted() -> None:
    frames = ScenePresentationRegistry()
    generations = FrameGenerations()
    policy = FrameClosePolicy(frames, HeldScenes(), generations)
    scene = SceneId("tests")
    frames.record(scene, ScenePresentation("results"))
    old = generations.next("results")
    current = generations.next("results")
    assert isinstance(policy.current("results", []), FrameEndRefused)
    assert not isinstance(policy.current("results", [scene]), FrameEndRefused)
    assert isinstance(policy.pressed("results", scene, old, [scene]), FrameEndRefused)
    assert not isinstance(
        policy.pressed("results", scene, current, [scene]), FrameEndRefused
    )
