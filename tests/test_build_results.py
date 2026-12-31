"""Parse pytest outcomes and offer actions for the failures still on screen."""

from __future__ import annotations

from typing import TYPE_CHECKING

from typer.testing import CliRunner

from punt_lux.build.results import BuildState, PytestLineParser, TestRecord as Record
from punt_lux.build.scene import BuildScene
from punt_lux.cli.__main__ import app

if TYPE_CHECKING:
    import pytest


def test_reads_verbose_results_and_collection_errors() -> None:
    lines = [
        "collecting ... collected 4 items",
        "tests/test_example.py::test_ok PASSED                          [ 25%]",
        "tests/test_example.py::test_bad[id with spaces] FAILED        [ 50%]",
        "tests/test_example.py::test_fixture ERROR                     [ 75%]",
        "tests/test_example.py::test_skip SKIPPED (needs a tool)       [100%]",
        "FAILED tests/test_example.py::test_bad[id with spaces] - assert False",
        "ERROR tests/test_import.py - ModuleNotFoundError",
    ]
    assert list(PytestLineParser.records(lines)) == [
        Record("tests/test_example.py::test_ok", "passed"),
        Record("tests/test_example.py::test_bad[id with spaces]", "failed"),
        Record("tests/test_example.py::test_fixture", "error"),
        Record("tests/test_example.py::test_skip", "skipped", "(needs a tool)"),
        Record(
            "tests/test_example.py::test_bad[id with spaces]", "failed", "assert False"
        ),
        Record("tests/test_import.py", "error", "ModuleNotFoundError"),
    ]


def test_targeted_rerun_leaves_other_failures_in_place() -> None:
    state = BuildState()
    state.begin(("pytest",), selective=False)
    assert state.apply("test_file.py::test_a FAILED")
    assert not state.apply("test_file.py::test_a FAILED")
    assert state.apply("test_file.py::test_b ERROR")
    state.finish(1)
    assert tuple(state.failed_nodes) == ("test_file.py::test_a", "test_file.py::test_b")
    state.begin(("pytest", "test_file.py::test_a"), selective=True)
    assert state.command[-1] == "test_file.py::test_a"
    assert str(state.status) == "running"
    assert state.apply("test_file.py::test_a PASSED")
    state.finish(0)
    assert state.count("passed") == 1
    assert state.failed_nodes == ("test_file.py::test_b",)
    assert state.status == "failed"


def test_scene_offers_repeatable_reruns_and_rejects_stale_clicks() -> None:
    state = BuildState()
    state.begin(("pytest",), selective=False)
    state.apply("test_file.py::test_a FAILED")
    state.finish(1)
    scene = BuildScene("build-results", "Build Results", state)
    request = scene.render(interactive=True)
    assert request.frame is not None and request.frame.flags is not None
    assert request.frame.frame_id == "build-results"
    assert not request.frame.flags.floating
    assert request.elements[-1]["children"] == [
        {
            "kind": "button",
            "id": "rerun-0",
            "label": "Rerun",
            "disabled": False,
            "publish": {
                "topic": scene.topic,
                "payload": {
                    "kind": "button_clicked",
                    "scene_id": "build-results",
                    "revision": state.revision,
                    "element_id": "rerun-0",
                },
            },
        },
        {"kind": "text", "id": "result-0", "content": "FAILED  test_file.py::test_a"},
    ]
    click = {
        "kind": "button_clicked",
        "scene_id": "build-results",
        "revision": state.revision,
        "element_id": "rerun-0",
    }
    assert scene.resolve(scene.topic, click) == ("test_file.py::test_a",)
    assert scene.resolve(scene.topic, {**click, "element_id": "failed"}) == (
        "test_file.py::test_a",
    )
    assert scene.resolve(scene.topic, {**click, "element_id": "all"}) == ()
    state.begin(("pytest", "test_file.py::test_a"), selective=True)
    state.finish(1)
    assert scene.resolve(scene.topic, click) is None
    assert scene.resolve(scene.topic, {**click, "revision": state.revision}) == (
        "test_file.py::test_a",
    )


def test_empty_run_reports_pytest_exit_without_test_rows() -> None:
    state = BuildState()
    state.begin(("pytest",), selective=False)
    state.finish(5)
    assert state.records == ()
    assert state.status == "failed"
    assert BuildScene("results", "Build Results", state).render(
        interactive=False
    ).elements == [
        {
            "kind": "text",
            "id": "summary",
            "content": "FAILED  |  0 passed  |  0 failed  |  0 errors  |  0 skipped",
        },
        {"kind": "text", "id": "run-detail", "content": "pytest exited with status 5."},
    ]


def test_build_cli_passes_arguments_and_preserves_exit_status(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class Runner:
        def __init__(self, frame_id: str, title: str, args: tuple[str, ...]) -> None:
            assert (frame_id, title, args) == ("custom", "Tests", ("-k", "example"))

        async def run(self, *, once: bool) -> int:
            assert once
            return 5

    monkeypatch.setattr("punt_lux.cli.build.BuildRunner", Runner)
    result = CliRunner().invoke(
        app,
        [
            "build",
            "--frame-id",
            "custom",
            "--title",
            "Tests",
            "--once",
            "--",
            "-k",
            "example",
        ],
    )
    assert result.exit_code == 5, result.output
