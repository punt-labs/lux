"""Every door that shows a scene offers the ask for a look."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pytest
from typer.testing import CliRunner

from punt_lux.cli import scene as cli_scene
from punt_lux.tools import write_tools

if TYPE_CHECKING:
    from punt_lux.wire.operations.render import RenderRequest


@pytest.mark.parametrize("asked", [False, True])
def test_the_mcp_tool_carries_the_ask(
    monkeypatch: pytest.MonkeyPatch, *, asked: bool
) -> None:
    seen: list[RenderRequest] = []

    async def capture(ctx: object, request: RenderRequest, **_: object) -> object:
        seen.append(request)
        raise LookupError

    monkeypatch.setattr(write_tools, "scene_show_command", capture)
    with pytest.raises(LookupError):
        write_tools.show("s", [], worth_a_look=asked)

    assert seen[0].worth_a_look is asked


@pytest.mark.parametrize("asked", [False, True])
def test_the_cli_carries_the_ask_in_its_body(
    monkeypatch: pytest.MonkeyPatch, *, asked: bool
) -> None:
    seen: list[RenderRequest] = []

    def capture(ctx: object, request: RenderRequest, **_: object) -> object:
        seen.append(request)
        raise LookupError

    def no_client(*_args: object, **_kwargs: object) -> None:
        return None

    monkeypatch.setattr(cli_scene, "connect_client", no_client)
    monkeypatch.setattr(cli_scene, "scene_show", capture)
    body = json.dumps({"elements": [], "worth_a_look": asked})
    CliRunner().invoke(cli_scene.scene_app, ["show", "s", body])

    assert seen[0].worth_a_look is asked
