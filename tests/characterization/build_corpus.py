"""Regenerate the characterization snapshot corpus.

Run this once when a tool's behavior intentionally changes::

    uv run --extra display python -m tests.characterization.build_corpus

Every scenario lives in :data:`SCENARIOS` below. The build invokes each
scenario through :class:`ToolExerciser`, captures the response, and writes
``tests/characterization/snapshots/<scenario_name>.json``.

The replay test in ``test_parity.py`` loads every JSON file in that
directory and asserts the live response matches the recorded one. The
corpus IS the contract; this script is just the recorder.

Determinism note: ``Snapshot.to_file`` writes setups with sorted keys for
diff stability. Before recording each scenario, we round-trip its setup
through JSON so the in-memory dict order matches what replay will see —
otherwise the tool's ``json.dumps`` output would differ by key order
between record and replay.
"""

from __future__ import annotations

import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from tests.picture_double import picture_payload

from .exerciser import ToolExerciser
from .snapshot import Snapshot

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

__all__ = ["SCENARIOS", "Scenario", "build_all"]


SNAPSHOT_DIR = Path(__file__).parent / "snapshots"


@dataclass(frozen=True, slots=True)
class Scenario:
    """One row in the corpus: a tool, its inputs, and its stub setup.

    The scenario name becomes the snapshot filename. Names must be unique
    and stable — renaming a scenario orphans the previous snapshot and
    creates a new one with no history.
    """

    name: str
    tool: str
    inputs: Mapping[str, object]
    setup: Mapping[str, object]

    def record(self) -> Snapshot:
        """Run the scenario and return the captured :class:`Snapshot`."""
        setup = self.canonical(self.setup)
        inputs = self.canonical(self.inputs)
        response = ToolExerciser.call(self.tool, inputs, setup)
        return Snapshot(
            tool=self.tool,
            inputs=tuple(inputs.items()),
            setup=setup,
            response=response,
        )

    def path(self, root: Path = SNAPSHOT_DIR) -> Path:
        return root / f"{self.name}.json"

    @staticmethod
    def canonical(data: Mapping[str, object]) -> dict[str, object]:
        """Round-trip a mapping through JSON with sorted keys.

        The snapshot file stores ``setup`` with ``sort_keys=True``.
        Replaying means reading that sorted JSON and feeding it back to
        the tool. The record-time call must see the same key order;
        otherwise the tool's own ``json.dumps`` of a dict result would
        print keys in insertion order at record and sorted order at
        replay — and the responses would diverge for nothing more than
        dict iteration order.
        """
        roundtripped: dict[str, object] = json.loads(
            json.dumps(dict(data), sort_keys=True)
        )
        return roundtripped


# ---------------------------------------------------------------------------
# Display lifecycle scenarios — clear, show, update. These are the tools that
# mutate or observe the display's session/scene state without going through the
# introspection query path. ``display_info(part="mode")`` returns a typed model,
# so tests/tools/test_display_parts.py covers it, not this text corpus.
# ---------------------------------------------------------------------------


LIFECYCLE_SCENARIOS: tuple[Scenario, ...] = (
    Scenario(
        name="repo-enablement-relative-path",
        tool="enablement",
        inputs={"repo": "relative-checkout", "action": "enable"},
        setup={},
    ),
    Scenario(
        name="repo-status-relative-path",
        tool="status",
        inputs={"repo": "relative-checkout"},
        setup={},
    ),
    Scenario(
        name="clear-running",
        tool="clear",
        inputs={},
        setup={"display_running": True, "client": {"clear": {}}},
    ),
    Scenario(
        name="clear-display-off",
        tool="clear",
        inputs={},
        setup={"display_running": False},
    ),
    Scenario(
        # The replay store is fresh and empty, so a scene-scoped clear of an unknown
        # id honestly reports not_found rather than a false "cleared".
        name="clear_scene-unknown",
        tool="clear_scene",
        inputs={"scene_id": "s1"},
        setup={"display_running": True, "client": {"clear": {}}},
    ),
    Scenario(
        name="show-shown",
        tool="show",
        inputs={
            "scene_id": "s1",
            "elements": [
                {"kind": "text", "id": "t1", "content": "Hello", "style": "heading"},
                {"kind": "button", "id": "b1", "label": "OK"},
            ],
        },
        setup={
            "display_running": True,
            "client": {"show": {"return": {"scene_id": "s1", "ts": 1000.0}}},
        },
    ),
    Scenario(
        name="show-framed",
        tool="show",
        inputs={
            "scene_id": "s1",
            "elements": [{"kind": "text", "id": "t1", "content": "Hi"}],
            "frame_id": "dash",
            "frame_title": "Dashboard",
        },
        setup={"display_running": True},
    ),
    Scenario(
        name="show-framed-ttl",
        tool="show",
        inputs={
            "scene_id": "s1",
            "elements": [{"kind": "text", "id": "t1", "content": "Hi"}],
            "frame_id": "dash",
            "frame_ttl_seconds": 5.0,
        },
        setup={"display_running": True},
    ),
    Scenario(
        name="show-bad-frame-ttl",
        tool="show",
        inputs={
            "scene_id": "s1",
            "elements": [],
            "frame_ttl_seconds": 0,
        },
        setup={"display_running": True, "client": {}},
    ),
    Scenario(
        name="show-bad-frame-size",
        tool="show",
        inputs={
            "scene_id": "s1",
            "elements": [],
            "frame_size": [800],
        },
        setup={"display_running": True, "client": {}},
    ),
    Scenario(
        name="show-bad-frame-layout",
        tool="show",
        inputs={
            "scene_id": "s1",
            "elements": [],
            "frame_layout": "grid",
        },
        setup={"display_running": True, "client": {}},
    ),
    Scenario(
        name="show-bad-layout",
        tool="show",
        inputs={
            "scene_id": "s1",
            "elements": [],
            "layout": "diagonal",
        },
        setup={"display_running": True, "client": {}},
    ),
    # ``update`` mutates the Hub's authoritative store first. A scene the Hub
    # does not show is refused whole, set or remove alike: the frame is gone, so
    # the caller learns to stop updating it. These two scenarios pin that under an
    # empty Hub. The scene/element ids never collide with any other scenario's installs.
    Scenario(
        name="update-set-unknown-element",
        tool="update",
        inputs={
            "scene_id": "upd-scene",
            "patches": [{"id": "upd-missing", "set": {"content": "New text"}}],
        },
        setup={"display_running": True, "client": {}},
    ),
    Scenario(
        name="update-remove-unknown-element",
        tool="update",
        inputs={
            "scene_id": "upd-scene",
            "patches": [{"id": "upd-missing", "remove": True}],
        },
        setup={"display_running": True, "client": {}},
    ),
)


# ---------------------------------------------------------------------------
# Composition scenarios — show_table, set_menu.
# These tools assemble higher-level structures (tables, menu
# trees) on top of show(); the corpus pins their response shape so the
# migration cannot drift on convenience-wrapper output.
# ---------------------------------------------------------------------------


COMPOSITION_SCENARIOS: tuple[Scenario, ...] = (
    Scenario(
        name="show_table-shown",
        tool="show_table",
        inputs={
            "scene_id": "issues",
            "columns": ["ID", "Title", "Status"],
            "rows": [
                ["ISS-1", "Fix login timeout", "Open"],
                ["ISS-2", "Add dark mode", "In Progress"],
            ],
            "filters": [
                {"type": "search", "column": [0, 1], "hint": "Filter..."},
                {"type": "combo", "column": 2, "items": ["All", "Open"]},
            ],
            "detail": {
                "fields": ["ID", "Status"],
                "rows": [["ISS-1", "Open"], ["ISS-2", "In Progress"]],
                "body": ["Login times out.", "Add dark-mode toggle."],
            },
            "title": "Issue Explorer",
        },
        setup={
            "display_running": True,
            "client": {"show": {"return": {"scene_id": "issues", "ts": 1000.0}}},
        },
    ),
    Scenario(
        name="show_table-minimal",
        tool="show_table",
        inputs={
            "scene_id": "tbl-min",
            "columns": ["A"],
            "rows": [["x"]],
        },
        setup={
            "display_running": True,
            "client": {"show": {"return": {"scene_id": "tbl-min", "ts": 1000.0}}},
        },
    ),
    # set_menu is a Hub write now: it stores the menu bar in the Hub registry
    # (the replicator pushes it) instead of reaching the display, so its setup
    # declares no client stub. Its string return is unchanged and still pinned.
    Scenario(
        name="set_menu-ok",
        tool="set_menu",
        inputs={
            "menus": [
                {
                    "label": "Tools",
                    "items": [
                        {"label": "Run", "id": "run-btn"},
                        {"label": "---"},
                        {"label": "Build", "id": "build-btn"},
                    ],
                }
            ]
        },
        setup={"session_key": "corpus-set-menu", "identified": True},
    ),
)


# ---------------------------------------------------------------------------
# Introspection scenarios — read-only tools that return JSON for an agent
# to consume. Every read endpoint gets at least one snapshot under a known
# fixture response and one under "display not running" so the corpus
# covers both halves of the short-circuit pattern in tools.py.
# ---------------------------------------------------------------------------


INTROSPECTION_SCENARIOS: tuple[Scenario, ...] = (
    # inspect_scene, list_scenes, list_clients, list_menus, list_recent_events,
    # and list_errors now return typed models (Hub-authoritative reads, or the
    # display facts proxied), so they leave the string-parity corpus. Their
    # behavior is pinned by the typed operation tests under tests/operations/.
    # get_display_info for every part but ``mode`` (meta, window, theme, state,
    # link) now returns typed models (their MCP output schema is derived from the
    # model), so they leave the string-parity corpus -- ToolExerciser.call
    # requires a str return (see its docstring) and raises ToolCallError on
    # anything else. display_link_get's connected and disconnected/held
    # shapes, with every discriminated field (linkage, retry_delay_seconds,
    # live_scene_count, hub_host, hub_pid), are pinned by
    # tests/operations/test_display_link.py and, across all four client
    # surfaces (MCP tool, REST route, CLI, library facade),
    # tests/test_display_link_surface_parity.py.
    Scenario(
        # ping's failure path now raises ToolError rather than returning a
        # string (fastmcp-idiomatic error signaling), so it has no snapshot
        # here -- the corpus format pins string responses only. The raise is
        # covered directly by tests/test_tools.py's TestPingNoAutoSpawn.
        name="ping-rtt",
        tool="ping",
        inputs={},
        setup={
            "display_running": True,
            "time": 1000.042,
            "client": {"ping": {"return": {"ts": 1000.0, "display_ts": 1000.005}}},
        },
    ),
    Scenario(
        name="screenshot-picture",
        tool="screenshot",
        inputs={},
        setup={
            "display_running": True,
            "client": {
                "query": {
                    "method": "screenshot",
                    "result": picture_payload(),
                }
            },
        },
    ),
)


# ---------------------------------------------------------------------------
# Control scenarios — the set_* tools that mutate display state. Each
# snapshot pins the response shape (not the rendered output, which is
# verified manually); set_menu lives with the composition family because
# it composes menu trees.
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# The display setters (set_theme, set_window_settings, set_frame_state) return
# their write's own result model, not a status string, so they are proven by the
# typed operation/adapter tests under tests/operations/ rather than pinned here.
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# Interaction scenarios — ``recv`` drains the next queued event or returns the
# literal ``"none"`` when the inbox is empty. The snapshot pair pins both halves
# so the inputs family can verify event delivery survives the migration.
# ---------------------------------------------------------------------------


INTERACTION_SCENARIOS: tuple[Scenario, ...] = (
    Scenario(
        name="recv-empty",
        tool="recv",
        inputs={},
        setup={"inbox_empty": True},
    ),
    Scenario(
        name="recv-button-click",
        tool="recv",
        inputs={},
        setup={
            "inbox_event": {
                "topic": "ui.button.click",
                "payload": {
                    "element_id": "btn-submit",
                    "action": "click",
                    "value": True,
                },
            }
        },
    ),
    Scenario(
        name="recv-slider-change",
        tool="recv",
        inputs={},
        setup={
            "inbox_event": {
                "topic": "ui.slider.changed",
                "payload": {
                    "element_id": "slider-temp",
                    "action": "changed",
                    "value": 42.5,
                },
            }
        },
    ),
)


# ---------------------------------------------------------------------------
# Pub-sub scenarios — Agent Subscribe / Publish tools (subscribe, unsubscribe,
# publish). The tools operate on the Hub's in-process SubscriptionRegistry;
# the stub setup only needs to override the session_key ContextVar so each
# scenario runs against a fresh per-connection scope.
# ---------------------------------------------------------------------------


PUBSUB_SCENARIOS: tuple[Scenario, ...] = (
    Scenario(
        name="subscribe-ok",
        tool="subscribe",
        inputs={"topic": "work.saved"},
        setup={"display_running": False, "session_key": "corpus-subscribe-ok"},
    ),
    Scenario(
        name="unsubscribe-unknown",
        tool="unsubscribe",
        inputs={"topic": "ghost"},
        setup={"display_running": False, "session_key": "corpus-unsubscribe-unknown"},
    ),
    Scenario(
        name="publish-no-subscribers",
        tool="publish",
        inputs={"topic": "no.one.listening", "payload": {"id": "btn1"}},
        setup={"display_running": False, "session_key": "corpus-publish-empty"},
    ),
)


# ---------------------------------------------------------------------------
# Identity scenarios — ``identify`` records the caller's declared identity against
# its session scope and returns ``"identified:<name>"``, or ``"error: <reason>"``
# for a malformed declaration. The stub setup only overrides the session_key so
# each scenario binds a fresh connection; no display is involved.
# ---------------------------------------------------------------------------


IDENTITY_SCENARIOS: tuple[Scenario, ...] = (
    Scenario(
        name="identify-conversation",
        tool="identify",
        inputs={
            "kind": "mcp-session",
            "name": "OpenCode 0123456789abcdef",
            "repo": "/work/lux",
            "agent": "opencode",
            "friendly": "OpenCode · Release notes",
        },
        setup={"display_running": False, "session_key": "corpus-conversation"},
    ),
    Scenario(
        name="identify-agent",
        tool="identify",
        inputs={
            "kind": "mcp-session",
            "name": "claude",
            "repo": "/work/lux",
            "agent": "claude",
        },
        setup={"display_running": False, "session_key": "corpus-identify-agent"},
    ),
    Scenario(
        name="identify-headless-cli",
        tool="identify",
        inputs={"kind": "cli", "name": "lux-cli"},
        setup={"display_running": False, "session_key": "corpus-identify-headless"},
    ),
    Scenario(
        name="identify-bad-kind",
        tool="identify",
        inputs={"kind": "daemon", "name": "x"},
        setup={"display_running": False, "session_key": "corpus-identify-bad-kind"},
    ),
)


# ---------------------------------------------------------------------------
# Callback scenarios — ``register_callback`` requires a connection that holds
# luxd's listen leg, because a menu click is delivered by push and a connection
# with no leg could never learn of it. A bare MCP session has none, so a tool call
# with no applet behind it is refused with the push
# requirement — the behavior the corpus pins, since it is what an agent calling
# the tool directly will meet. The identity gate behind it, and the happy path
# (which needs both a leg and a prior ``identify``), are covered by the operation
# and tool unit tests instead.
# ---------------------------------------------------------------------------


CALLBACK_SCENARIOS: tuple[Scenario, ...] = (
    Scenario(
        name="register-callback-no-listen-leg",
        tool="register_callback",
        inputs={"callback_id": "notes", "label": "Notes"},
        setup={
            "display_running": False,
            "session_key": "corpus-register-callback-no-listen-leg",
        },
    ),
    Scenario(
        name="unregister-callback-no-listen-leg",
        tool="unregister_callback",
        inputs={"callback_id": "notes"},
        setup={
            "display_running": False,
            "session_key": "corpus-unregister-callback-no-listen-leg",
        },
    ),
    Scenario(
        name="pending-callbacks-empty",
        tool="pending_callbacks",
        inputs={},
        setup={
            "display_running": False,
            "session_key": "corpus-pending-callbacks-empty",
        },
    ),
)


# ---------------------------------------------------------------------------
# Service scenarios -- registering a service needs a listen leg for the same
# reason a callback does, so a bare MCP session is refused with the push
# requirement; listing with nothing registered says so.
# ---------------------------------------------------------------------------


SERVICE_SCENARIOS: tuple[Scenario, ...] = (
    Scenario(
        name="service-register-no-listen-leg",
        tool="service_register",
        inputs={"service": "terminal"},
        setup={
            "display_running": False,
            "session_key": "corpus-service-register-no-listen-leg",
        },
    ),
    Scenario(
        name="service-ls-empty",
        tool="service_ls",
        inputs={},
        setup={"display_running": False, "session_key": "corpus-service-ls-empty"},
    ),
    Scenario(
        name="terminal-launcher-add-no-daemon",
        tool="terminal_launcher_add",
        inputs={"name": "top", "command": "top", "host": "pembroke"},
        setup={
            "display_running": False,
            "session_key": "corpus-terminal-launcher-add",
            "identified": True,
        },
    ),
    Scenario(
        name="terminal-launcher-ls-no-daemon",
        tool="terminal_launcher_ls",
        inputs={"host": "pembroke"},
        setup={
            "display_running": False,
            "session_key": "corpus-terminal-launcher-ls",
            "identified": True,
        },
    ),
    Scenario(
        name="terminal-launcher-remove-no-daemon",
        tool="terminal_launcher_remove",
        inputs={"name": "top", "host": "pembroke"},
        setup={
            "display_running": False,
            "session_key": "corpus-terminal-launcher-remove",
            "identified": True,
        },
    ),
    Scenario(
        name="board-read-unplaced",
        tool="board_read",
        inputs={},
        setup={"display_running": False, "session_key": "corpus-board-read"},
    ),
    Scenario(
        name="board-append-unplaced",
        tool="board_append",
        inputs={"post": {"request_id": "one", "kind": "note", "payload": {}}},
        setup={"display_running": False, "session_key": "corpus-board-append"},
    ),
    Scenario(
        name="files-open-unidentified",
        tool="files_open",
        inputs={"path": "/srv/project/notes.md"},
        setup={
            "display_running": False,
            "session_key": "corpus-files-open-unidentified",
        },
    ),
)


SCENARIOS: tuple[Scenario, ...] = (
    LIFECYCLE_SCENARIOS
    + COMPOSITION_SCENARIOS
    + INTROSPECTION_SCENARIOS
    + INTERACTION_SCENARIOS
    + PUBSUB_SCENARIOS
    + IDENTITY_SCENARIOS
    + CALLBACK_SCENARIOS
    + SERVICE_SCENARIOS
)


def build_all(scenarios: Sequence[Scenario] = SCENARIOS) -> list[Path]:
    """Record every scenario and return the list of written paths."""
    SNAPSHOT_DIR.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for scenario in scenarios:
        snap = scenario.record()
        snap.to_file(scenario.path())
        written.append(scenario.path())
    return written


if __name__ == "__main__":
    paths = build_all()
    for path in paths:
        sys.stdout.write(f"wrote {path}\n")
