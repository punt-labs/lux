"""Parse pytest outcomes and offer actions for the failures still on screen."""

from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path
from typing import TYPE_CHECKING

from typer.testing import CliRunner

from punt_lux.client.facade import LuxClient
from punt_lux.kernel.hub_paths import HubPaths
from punt_lux.wire.model.client_identity import ClientIdentity
from punt_lux.wire.model.terminal_origin import TerminalOrigin
from punt_lux_test.cli import app
from punt_lux_test.harness import TestHarness as Harness
from punt_lux_test.pytest_command import PytestCommand
from punt_lux_test.pytest_harness import PytestHarness
from punt_lux_test.results import BuildState, TestRecord as Record
from punt_lux_test.runner import BuildRunner
from punt_lux_test.scene import BuildScene

if TYPE_CHECKING:
    import pytest


def _read_hub_port(_paths: HubPaths) -> int:
    return 1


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
    harness = PytestHarness(())
    assert [record for line in lines if (record := harness.parse_line(line))] == [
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
    state = BuildState(PytestHarness(()))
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
    state = BuildState(PytestHarness(()))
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
    state = BuildState(PytestHarness(()))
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
        def __init__(self, frame_id: str, title: str, harness: Harness) -> None:
            assert (frame_id, title) == ("custom", "Tests")
            assert harness.command_for(())[-2:] == ("-k", "example")

        async def run(self, *, once: bool) -> int:
            assert once
            return 5

    monkeypatch.setattr("punt_lux_test.cli.BuildRunner", Runner)
    result = CliRunner().invoke(
        app,
        [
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


def test_quiet_pytest_config_still_publishes_live_outcomes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(HubPaths, "read_port", _read_hub_port)
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("PYTEST_ADDOPTS", raising=False)
    monkeypatch.setenv("PYTEST_DISABLE_PLUGIN_AUTOLOAD", "1")
    monkeypatch.setenv("PATH", f"{Path(sys.executable).parent}{os.pathsep}{os.defpath}")
    (tmp_path / "pyproject.toml").write_text(
        '[tool.pytest.ini_options]\naddopts = "-q"\n'
    )
    (tmp_path / "test_fixture.py").write_text(
        "def test_ok():\n    pass\n\ndef test_bad():\n    assert False\n"
    )
    live: list[tuple[Record, ...]] = []

    async def publish(self: BuildRunner, *, interactive: bool) -> None:
        if self._state.status == "running":
            live.append(self._state.records)

    monkeypatch.setattr(BuildRunner, "_publish", publish)
    runner = BuildRunner(
        "results", "Build Results", PytestHarness(("test_fixture.py",))
    )
    assert asyncio.run(runner.run(once=True)) == 1
    assert runner._state.command == (
        "pytest",
        "-vv",
        "--tb=short",
        "--color=no",
        "test_fixture.py",
    )
    assert live[:3] == [
        (),
        (Record("test_fixture.py::test_ok", "passed"),),
        (
            Record("test_fixture.py::test_ok", "passed"),
            Record("test_fixture.py::test_bad", "failed"),
        ),
    ]


def test_default_build_identity_and_frame_are_scoped_to_the_terminal(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(HubPaths, "read_port", _read_hub_port)
    clients: list[tuple[str, str]] = []
    for_identity = LuxClient.for_identity

    def client(identity: ClientIdentity, *, origin: TerminalOrigin) -> LuxClient:
        clients.append((identity.name, origin.session))
        return for_identity(identity, origin=origin)

    monkeypatch.setattr(LuxClient, "for_identity", staticmethod(client))
    monkeypatch.delenv("TMUX", raising=False)
    expected = ["build-results-abcdef01.1", "build-results-abcdef01.2", "custom"]
    for session, override, frame in zip(
        ("abcdef01.1", "abcdef01.2", "abcdef01.2"),
        (None, None, "custom"),
        expected,
        strict=True,
    ):
        monkeypatch.setenv("LUX_TERM_SESSION", session)
        request = BuildRunner(
            override, "Build Results", PytestHarness(())
        )._scene.render(interactive=True)
        assert request.frame is not None
        assert request.scene_id == request.frame.frame_id == frame
        assert clients[-1] == (frame, session)
    monkeypatch.delenv("LUX_TERM_SESSION")
    request = BuildRunner(None, "Build Results", PytestHarness(()))._scene.render(
        interactive=True
    )
    assert request.scene_id == f"build-results-pid-{os.getpid()}"
    assert clients[-1] == (request.scene_id, "")


def test_targeted_command_preserves_configuration_and_replaces_targets() -> None:
    args = (
        "old.py",
        "-c",
        "custom.ini",
        "--strict-markers",
        "-o",
        "cache_dir=cache",
        "--rootdir=project",
        "--cov=src",
        "--",
        "another.py",
    )
    command = PytestCommand(args)
    assert command.argv(()) == ("pytest", "-vv", "--tb=short", "--color=no", *args)
    selected = ("test_new.py::test_a", "test_new.py::test_b")
    assert command.argv(selected) == (
        "pytest",
        "-vv",
        "--tb=short",
        "--color=no",
        "-c",
        "custom.ini",
        "--strict-markers",
        "-o",
        "cache_dir=cache",
        "--rootdir=project",
        "--cov=src",
        "--",
        *selected,
    )
    assert PytestCommand(()).argv(selected) == (
        "pytest",
        "-vv",
        "--tb=short",
        "--color=no",
        "--",
        *selected,
    )


def test_fake_harness_runs_and_reruns_a_selected_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class FakeHarness:
        name = "fixture harness"

        def command_for(self, node_ids: tuple[str, ...]) -> tuple[str, ...]:
            script = (
                "import sys; print('OK repair') if sys.argv[1:] == ['repair'] "
                "else (print('noise'), print('OK checkout'), "
                "print('BAD repair'), sys.exit(7))"
            )
            return (sys.executable, "-c", script, *node_ids)

        def parse_line(self, line: str) -> Record | None:
            outcome, _, node = line.strip().partition(" ")
            if outcome in ("OK", "BAD"):
                return Record(node, "passed" if outcome == "OK" else "failed")
            return None

    async def publish(self: BuildRunner, *, interactive: bool) -> None:
        assert interactive

    async def exercise(runner: BuildRunner) -> None:
        assert await runner._run_tests((), interactive=True) == 7
        state = runner._state
        assert state.failed_nodes == ("repair",)
        assert state.detail == "fixture harness exited with status 7."
        runner._receive(
            runner._scene.topic,
            {
                "kind": "button_clicked",
                "scene_id": "results",
                "revision": state.revision,
                "element_id": "rerun-1",
            },
        )
        assert not runner._requests.empty()
        selected = runner._requests.get_nowait()
        assert selected == ("repair",)
        assert await runner._run_tests(selected, interactive=True) == 0
        assert state.records == (
            Record("checkout", "passed"),
            Record("repair", "passed"),
        )
        assert not state.detail

    monkeypatch.setattr(HubPaths, "read_port", _read_hub_port)
    monkeypatch.setattr(BuildRunner, "_publish", publish)
    harness = FakeHarness()
    assert isinstance(harness, Harness)
    asyncio.run(exercise(BuildRunner("results", "Results", harness)))
