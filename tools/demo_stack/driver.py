"""StackDriver — the agent's operations against a running stack."""

from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any, Self, cast, final

from punt_lux.client.cli_identity import CliIdentity
from punt_lux.wire.model.connection_scoped_id import ConnectionScopedId
from tools.demo_stack.errors import StackError
from tools.demo_stack.events import demo_events
from tools.demo_stack.state import CLIENT_NAME, CLIENT_WINDOW, PROCESS_ORDER, StackState

if TYPE_CHECKING:
    from typing import BinaryIO


class _MissingSceneError(StackError):
    """The Hub has not yet exposed the new scene to its Room."""


COMMAND_TIMEOUT = 30
# ImGui reads input once per frame: rest on the target before pressing, and
# hold the press for several frames.
CLICK_SETTLE = 0.25
# Both waits bound a loaded machine; a passing run returns as soon as the Display
# answers, so the bound costs nothing when it is not reached.
PAINT_WAIT = 20.0  # how long a shown scene may take to be painted once
PAINT_POLL = 0.1
EVENT_WAIT = 20.0  # how long a click may take to be recorded as an event
TOOL_HINTS = {
    "xdotool": "install xdotool (apt-get install xdotool)",
    "import": "install ImageMagick (apt-get install imagemagick)",
}


@final
class StackDriver:
    """Show scenes, click, press keys, screenshot and read events.

    Every child process gets only the stack's environment: DISPLAY names the
    Xvfb screen and HOME/LUX_SOCKET name the private Hub, never the operator's.
    """

    _state: StackState
    _bin_dir: Path
    __slots__ = ("_bin_dir", "_state")

    def __new__(cls, state: StackState, bin_dir: Path | None = None) -> Self:
        self = super().__new__(cls)
        self._state = state
        self._bin_dir = bin_dir or Path(sys.executable).parent
        return self

    def show(self, scene_id: str, elements_file: Path) -> str:
        """Install a scene from a RenderRequest JSON file through the Hub."""
        # --from is a passive report outside a terminal. Feed the interactive
        # command on stdin so large scene bodies stay out of the argument list.
        argv = [str(self._bin_dir / "lux"), "scene", "show", scene_id]
        try:
            with elements_file.open("rb") as source:
                shown = self._run(argv, stdin=source)
        except OSError as exc:
            msg = f"cannot show {elements_file}: {exc}"
            raise StackError(msg) from exc
        # The Display withholds the new frame's Room until it saves the layout.
        # Retry only the read; a second show would repeat the user's action.
        deadline = time.monotonic() + PAINT_WAIT
        while True:
            try:
                self.inspect(scene_id, geometry=False)
            except _MissingSceneError:
                if time.monotonic() >= deadline:
                    raise
                time.sleep(PAINT_POLL)
            else:
                return shown

    def inspect(self, scene_id: str, *, geometry: bool) -> str:
        """Return the Hub's stored scene tree, with painted rects if asked."""
        args = ["scene", "inspect", scene_id, "--json"]
        return self._lux(*args, *(["--geometry"] if geometry else []))

    def scenes(self) -> str:
        """List the demo output, excluding the CLI's own fixture window."""
        identity = CliIdentity.resolve(CLIENT_NAME)
        seat = ConnectionScopedId.compose(identity.connection_id, CLIENT_WINDOW)
        listing = self._json(self._lux("scene", "ls", "--json"), "scene list")
        try:
            for key in ("scenes", "frames"):
                if not isinstance(listing[key], list):
                    raise StackError(f"expected a list of {key} in the scene list")
                listing[key] = [row for row in listing[key] if row["frame_id"] != seat]
        except (KeyError, TypeError) as exc:
            raise StackError("invalid scene list: expected rows with frame_id") from exc
        return json.dumps(listing)

    def events(self, count: int) -> str:
        """Return recent interaction events as JSON."""
        self._require_stack_up(["demo-stack", "events"])
        return demo_events(self._state, count)

    def ping(self) -> str:
        """Ping the Display through the Hub; raise with the reason if unlinked."""
        return self._lux("ping", "--timeout", "1")

    def screenshot(self, out: Path) -> Path:
        """Capture the whole Xvfb screen to ``out`` as a PNG, whatever its suffix."""
        out.parent.mkdir(parents=True, exist_ok=True)
        self._run(["import", "-window", "root", f"png:{out}"])
        return out

    def click(
        self,
        x: int,
        y: int,
        *,
        expect_event: bool = False,
        expect_element: str = "",
    ) -> str:
        """Click at (x, y) in the Display window; return what was clicked.

        Raises:
            StackError: no single Display window, or ``expect_event`` and the
                Display recorded no new event (or one for an element other than
                ``expect_element``). The event log is the Display's, so this
                proves the Display saw the click, not that the Hub handled it;
                check the Hub with ``inspect`` or ``scenes``.
        """
        window, title = self.window()
        before = self._newest_event() if expect_event else None
        self._run(["xdotool", "mousemove", "--window", window, str(x), str(y)])
        time.sleep(CLICK_SETTLE)
        self._press()
        done = f"clicked ({x}, {y}) in window {window} {title!r}"
        if expect_event:
            self._await_event(before, done, expect_element)
        return done

    def double_click(self, x: int, y: int) -> str:
        """Press button 1 twice at (x, y), quickly enough to be a double-click."""
        moved = self.move(x, y)
        self._run(["xdotool", "click", "--repeat", "2", "--delay", "80", "1"])
        time.sleep(CLICK_SETTLE)
        return f"double-clicked; {moved}"

    def resize(self, width: int, height: int) -> str:
        """Give the Display window the size ``width`` by ``height``."""
        window, title = self.window()
        self._run(self.resize_command(window, width, height))
        time.sleep(CLICK_SETTLE)
        return f"resized window {window} {title!r} to {width}x{height}"

    @staticmethod
    def resize_command(window: str, width: int, height: int) -> list[str]:
        """Return the xdotool call that sizes ``window``."""
        return ["xdotool", "windowsize", window, str(width), str(height)]

    def type_text(self, text: str) -> str:
        """Type ``text`` into the Display window, as a person would."""
        window, title = self.window()
        self._run(["xdotool", "windowfocus", "--sync", window])
        self._run(self.type_command(text))
        time.sleep(CLICK_SETTLE)
        return f"typed {text!r} in window {window} {title!r}"

    @staticmethod
    def type_command(text: str) -> list[str]:
        """Return the xdotool call that types ``text``, a leading dash included."""
        return ["xdotool", "type", "--delay", "30", "--", text]

    def move(self, x: int, y: int) -> str:
        """Move the pointer to (x, y) in the Display window without pressing."""
        window, title = self.window()
        self._run(["xdotool", "mousemove", "--window", window, str(x), str(y)])
        time.sleep(CLICK_SETTLE)
        return f"moved to ({x}, {y}) in window {window} {title!r}"

    def scroll(self, x: int, y: int, direction: str, notches: int) -> str:
        """Turn the mouse wheel with the pointer at (x, y) in the Display window."""
        moved = self.move(x, y)
        self._run(self.scroll_command(direction, notches))
        time.sleep(CLICK_SETTLE)
        return f"scrolled {direction} {notches}; {moved}"

    @staticmethod
    def scroll_command(direction: str, notches: int) -> list[str]:
        """Return the xdotool call for notches of the wheel up or down."""
        button = {"up": "4", "down": "5"}[direction]
        return ["xdotool", "click", "--repeat", str(notches), button]

    def _press(self) -> None:
        """Press and release button 1; release even if the press or wait failed."""
        try:
            self._run(["xdotool", "mousedown", "1"])
            time.sleep(CLICK_SETTLE)
        except BaseException as exc:
            try:
                self._run(["xdotool", "mouseup", "1"])
            except StackError as release:
                exc.add_note(f"button 1 may still be held: {release}")
            raise
        self._run(["xdotool", "mouseup", "1"])

    def click_element(
        self, scene_id: str, element_id: str, *, expect_event: bool = False
    ) -> str:
        """Click the painted center of an element.

        With ``expect_event`` the Display's new event must be for that element.
        The Display's event record carries no scene id, so the scene is not
        matched.
        """
        x, y = self.element_center(scene_id, element_id)
        done = self.click(x, y, expect_event=expect_event, expect_element=element_id)
        return f"{element_id}: {done}"

    def element_center(self, scene_id: str, element_id: str) -> tuple[int, int]:
        """Return the painted center of an element, in window coordinates."""
        deadline = time.monotonic() + PAINT_WAIT
        while True:
            tree = self._json(
                self.inspect(scene_id, geometry=True), f"scene {scene_id!r}"
            )
            geometry = tree.get("geometry", {})
            painted = geometry.get("kind") == "present" and element_id in geometry.get(
                "elements", {}
            )
            if painted or time.monotonic() >= deadline:
                break
            # The Display answers before it has painted the scene, and a frame can
            # paint a pass before its elements do.
            time.sleep(PAINT_POLL)
        if geometry.get("kind") != "present":
            msg = (
                f"scene {scene_id!r} has no painted geometry yet "
                f"(geometry kind: {geometry.get('kind')!r}); take a screenshot "
                "and retry once the Display has painted it"
            )
            raise StackError(msg)
        rects = geometry.get("elements", {})
        if element_id not in rects:
            msg = (
                f"element {element_id!r} of scene {scene_id!r} was not painted; "
                f"painted ids: {', '.join(sorted(rects)) or 'none'}"
            )
            raise StackError(msg)
        try:
            rect = rects[element_id]["rect"]
            center_x = round(rect["x"] + rect["width"] / 2)
            return center_x, round(rect["y"] + rect["height"] / 2)
        except (KeyError, TypeError) as exc:
            msg = f"element {element_id!r} of scene {scene_id!r} has a malformed rect"
            raise StackError(msg) from exc

    def key(self, name: str, *, expect_event: bool = False) -> str:
        """Focus the Display window, then press a key through XTEST."""
        window, title = self.window()
        before = self._newest_event() if expect_event else None
        self._run(["xdotool", "windowfocus", "--sync", window])
        self._run(self.key_command(name))
        done = f"pressed {name} in window {window} {title!r}"
        if expect_event:
            self._await_event(before, done, "")
        return done

    @staticmethod
    def key_command(name: str) -> list[str]:
        """Return the xdotool command: modifiers down, a pause, the key, a pause, up."""
        *mods, key = name.split("+")
        if not mods:
            return ["xdotool", "key", key]
        return [
            "xdotool",
            "keydown",
            *mods,
            "sleep",
            "0.05",
            "key",
            key,
            "sleep",
            "0.05",
            "keyup",
            *mods,
        ]

    def _newest_event(self) -> tuple[float, str, str] | None:
        """Return the newest event's identity, or None when there are none yet."""
        raw = self._json(self.events(1), "event list")
        try:
            events = raw["events"]
            if not events:
                return None
            newest = events[-1]
            return (
                float(newest["timestamp"]),
                str(newest["element_id"]),
                str(newest["event_kind"]),
            )
        except (KeyError, TypeError, ValueError) as exc:
            msg = f"unexpected event list shape: {raw!r}"
            raise StackError(msg) from exc

    def _await_event(
        self, before: tuple[float, str, str] | None, done: str, element_id: str
    ) -> None:
        """Wait for an event newer than ``before``; check it names ``element_id``."""
        deadline = time.monotonic() + EVENT_WAIT
        while time.monotonic() < deadline:
            newest = self._newest_event()
            if newest is not None and newest != before:
                if element_id and newest[1] != element_id:
                    msg = (
                        f"{done}, but the Display's new event was for {newest[1]!r} "
                        f"({newest[2]}), not {element_id!r}"
                    )
                    raise StackError(msg)
                return
            time.sleep(0.1)
        msg = f"{done}, but the Display recorded no new event in {EVENT_WAIT:.0f}s"
        raise StackError(msg)

    @staticmethod
    # Any: parsed JSON from the Hub, whose shape is checked at each use.
    def _json(text: str, what: str) -> dict[str, Any]:
        try:
            parsed = json.loads(text)
        except json.JSONDecodeError as exc:
            msg = f"the Hub's answer for {what} is not JSON: {text[:200]!r}"
            raise StackError(msg) from exc
        if not isinstance(parsed, dict):
            msg = f"the Hub's answer for {what} is not an object: {text[:200]!r}"
            raise StackError(msg)
        return cast("dict[str, Any]", parsed)

    def window(self) -> tuple[str, str]:
        """Return the one visible Display window's id and title."""
        display = self._state.processes.get("display")
        if display is None:
            msg = (
                "the state records no Display process: the stack did not finish "
                "starting; run `make demo-stack ARGS=stop` and start again"
            )
            raise StackError(msg)
        pid = display.pid
        found = self._run(
            ["xdotool", "search", "--onlyvisible", "--pid", str(pid)]
        ).split()
        if len(found) != 1:
            named = [
                (w, self._run(["xdotool", "getwindowname", w]).strip()) for w in found
            ]
            msg = (
                f"expected one visible Display window on {self._state.display}, "
                f"found {len(found)}: {named}"
            )
            raise StackError(msg)
        title = self._run(["xdotool", "getwindowname", found[0]]).strip()
        return found[0], title

    def _lux(self, *args: str) -> str:
        return self._run([str(self._bin_dir / "lux"), *args])

    def _require_stack_up(self, argv: list[str]) -> None:
        """Refuse a command unless every child is recorded and still ours."""
        recorded = self._state.processes
        missing: list[str] = [n for n in PROCESS_ORDER if n not in recorded]
        if not self._state.hub_port:
            missing.append("hub port")
        if not self._state.display:
            missing.append("X display")
        if missing:
            msg = (
                f"the stack did not finish starting (missing: {', '.join(missing)}); "
                "run `make demo-stack ARGS=stop` and start again"
            )
            raise StackError(msg)
        for name, process in recorded.items():
            identity = process.identity()
            if identity != "same":
                msg = (
                    f"the stack is gone ({name} pid {process.pid}: {identity}); "
                    f"cannot run `{' '.join(argv[:3])}`. Run "
                    "`make demo-stack ARGS=stop`, then start again"
                )
                raise StackError(msg)

    def _run(self, argv: list[str], *, stdin: BinaryIO | None = None) -> str:
        self._require_stack_up(argv)
        try:
            done = subprocess.run(
                argv,
                stdin=stdin,
                env=self._state.env(),
                capture_output=True,
                text=True,
                check=False,
                timeout=COMMAND_TIMEOUT,
            )
        except FileNotFoundError as exc:
            hint = TOOL_HINTS.get(Path(argv[0]).name, f"install {argv[0]}")
            msg = f"{argv[0]} not found; {hint}"
            raise StackError(msg) from exc
        except subprocess.TimeoutExpired as exc:
            msg = (
                f"{' '.join(argv[:3])} timed out after {COMMAND_TIMEOUT}s; "
                "check the stack is up with `make demo-stack ARGS=status`"
            )
            raise StackError(msg) from exc
        if done.returncode != 0:
            detail = done.stderr.strip() or done.stdout
            msg = f"{' '.join(argv[:3])} failed: {detail}"
            if argv[1:3] == ["scene", "inspect"]:
                try:
                    match json.loads(detail):
                        case {"code": "not_found"}:
                            raise _MissingSceneError(msg)
                        case _:
                            pass
                except json.JSONDecodeError as exc:
                    raise StackError(msg) from exc
            raise StackError(msg)
        return done.stdout
