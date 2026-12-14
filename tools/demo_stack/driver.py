"""StackDriver — the agent's operations against a running stack."""

from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path
from typing import Self, final

from tools.demo_stack.errors import StackError
from tools.demo_stack.state import StackState

COMMAND_TIMEOUT = 30
# ImGui reads input once per frame: rest on the target before pressing, and
# hold the press for several frames.
CLICK_SETTLE = 0.25
EVENT_WAIT = 3.0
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
        return self._lux("scene", "show", scene_id, "--from", str(elements_file))

    def inspect(self, scene_id: str, *, geometry: bool) -> str:
        """Return the Hub's stored scene tree, with painted rects if asked."""
        args = ["scene", "inspect", scene_id, "--json"]
        return self._lux(*args, *(["--geometry"] if geometry else []))

    def scenes(self) -> str:
        """List live scenes as JSON."""
        return self._lux("scene", "ls", "--json")

    def events(self, count: int) -> str:
        """Return recent interaction events as JSON."""
        return self._lux("event", "ls", "--count", str(count), "--json")

    def is_display_linked(self) -> bool:
        """Return whether the Hub can reach the Display."""
        try:
            self._lux("ping", "--timeout", "1")
        except StackError:
            return False
        return True

    def screenshot(self, out: Path) -> Path:
        """Capture the whole Xvfb screen to ``out`` as a PNG."""
        out.parent.mkdir(parents=True, exist_ok=True)
        self._run(["import", "-window", "root", str(out)])
        return out

    def click(self, x: int, y: int, *, expect_event: bool = False) -> str:
        """Click at (x, y) in the Display window; return what was clicked.

        Raises:
            StackError: no single Display window, or ``expect_event`` and the
                Hub saw no new event.
        """
        window, title = self.window()
        before = self._event_total()
        self._run(["xdotool", "mousemove", "--window", window, str(x), str(y)])
        time.sleep(CLICK_SETTLE)
        self._run(["xdotool", "mousedown", "1"])
        time.sleep(CLICK_SETTLE)
        self._run(["xdotool", "mouseup", "1"])
        done = f"clicked ({x}, {y}) in window {window} {title!r}"
        if expect_event:
            self._await_event(before, done)
        return done

    def click_element(
        self, scene_id: str, element_id: str, *, expect_event: bool = False
    ) -> str:
        """Click the painted center of an element."""
        x, y = self.element_center(scene_id, element_id)
        done = self.click(x, y, expect_event=expect_event)
        return f"{element_id}: {done}"

    def element_center(self, scene_id: str, element_id: str) -> tuple[int, int]:
        """Return the painted center of an element, in window coordinates."""
        geometry = json.loads(self.inspect(scene_id, geometry=True)).get("geometry", {})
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
        rect = rects[element_id]["rect"]
        center_x = round(rect["x"] + rect["width"] / 2)
        return center_x, round(rect["y"] + rect["height"] / 2)

    def key(self, name: str) -> str:
        """Focus the Display window, then press a key through XTEST."""
        window, title = self.window()
        self._run(["xdotool", "windowfocus", "--sync", window])
        self._run(["xdotool", "key", name])
        return f"pressed {name} in window {window} {title!r}"

    def _event_total(self) -> int:
        return int(json.loads(self.events(1))["total_buffered"])

    def _await_event(self, before: int, done: str) -> None:
        deadline = time.monotonic() + EVENT_WAIT
        while time.monotonic() < deadline:
            if self._event_total() > before:
                return
            time.sleep(0.1)
        msg = f"{done}, but the Hub saw no new event in {EVENT_WAIT:.0f}s"
        raise StackError(msg)

    def window(self) -> tuple[str, str]:
        """Return the one visible Display window's id and title."""
        pid = self._state.processes["display"].pid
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

    def _run(self, argv: list[str]) -> str:
        try:
            done = subprocess.run(
                argv,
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
            msg = f"{' '.join(argv[:3])} failed: {done.stderr.strip() or done.stdout}"
            raise StackError(msg)
        return done.stdout
