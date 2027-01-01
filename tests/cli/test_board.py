"""Validate CLI input locally and fail explicitly without a Hub."""

from typer.testing import CliRunner

from punt_lux.cli.board import board_app


def test_invalid_post_and_no_hub() -> None:
    runner = CliRunner()
    invalid = runner.invoke(board_app, ["append", "{}"])
    assert invalid.exit_code != 0 and "request_id" in invalid.output
    unavailable = runner.invoke(board_app, ["read"])
    assert unavailable.exit_code != 0 and "luxd is not running" in unavailable.output
