"""StackCli — one method per demo-stack subcommand."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Self, final

from tools.demo_stack.arguments import StackArguments
from tools.demo_stack.driver import StackDriver
from tools.demo_stack.errors import StackError
from tools.demo_stack.launcher import StackLauncher
from tools.demo_stack.registry import StackRegistry
from tools.demo_stack.state import ROOT_PARENT, StackState
from tools.demo_stack.stopper import StackStopper


@final
class StackCli:
    """Run one subcommand and return the process exit code."""

    _args: argparse.Namespace
    _registry: StackRegistry
    __slots__ = ("_args", "_registry")

    def __new__(cls, args: argparse.Namespace, registry: StackRegistry) -> Self:
        self = super().__new__(cls)
        self._args = args
        self._registry = registry
        return self

    @classmethod
    def main(cls, argv: list[str] | None = None, parent: Path = ROOT_PARENT) -> int:
        """Parse ``argv``, run the subcommand and report any StackError.

        ``parent`` is the directory holding the ``lux-demo-*`` stack roots.
        """
        cli = cls(StackArguments.parse(argv), StackRegistry(parent))
        try:
            cli._dispatch()
        except StackError as exc:
            print(f"demo-stack: {exc.report()}", file=sys.stderr)
            return 1
        return 0

    def _dispatch(self) -> None:
        commands: dict[str, Callable[[], None]] = {
            "start": self._start,
            "stop": self._stop,
            "list": self._list,
            "status": self._status,
            "restart": self._restart,
            "show": self._show,
            "inspect": self._inspect,
            "scenes": self._scenes,
            "events": self._events,
            "screenshot": self._screenshot,
            "move": self._move,
            "scroll": self._scroll,
            "click": self._click,
            "click-element": self._click_element,
            "key": self._key,
            "double-click": self._double_click,
            "type": self._type,
            "resize": self._resize,
        }
        commands[self._args.command]()

    def _driver(self) -> StackDriver:
        return StackDriver(StackState.load(self._args.state))

    def _start(self) -> None:
        print(StackLauncher(self._args.state).start().describe())

    def _stop(self) -> None:
        args = self._args
        if args.all:
            lines = self._registry.stop_all()
        elif args.root is not None:
            lines = self._registry.stop(args.root)
        else:
            lines = StackStopper(args.state).stop()
        for line in lines:
            print(line)
        if args.all and not lines:
            print("no demo stacks")
            return
        print("demo stack stopped")
        self._forget_vanished_stack()

    def _forget_vanished_stack(self) -> None:
        """Drop this checkout's record once its stack is gone; warn, never fail."""
        path = self._args.state
        try:
            if path.is_file() and StackState.load(path).is_vanished():
                StackState.forget(path)
        except StackError as exc:
            print(f"demo-stack: warning: {exc.report()}", file=sys.stderr)
        except OSError as exc:
            msg = f"cannot clear the record {path}: {exc}"
            print(f"demo-stack: warning: {msg}", file=sys.stderr)

    def _list(self) -> None:
        for line in self._registry.listing():
            print(line)

    def _status(self) -> None:
        state = StackState.load(self._args.state)
        if state.is_vanished():
            msg = "stack gone; run stop to clear the record"
            raise StackError(msg)
        print(state.describe())

    def _restart(self) -> None:
        launcher = StackLauncher(self._args.state)
        print(launcher.restart(self._args.process).describe())

    def _show(self) -> None:
        print(
            self._driver().show(self._args.scene_id, self._args.elements_file), end=""
        )

    def _inspect(self) -> None:
        driver = self._driver()
        print(driver.inspect(self._args.scene_id, geometry=self._args.geometry), end="")

    def _scenes(self) -> None:
        print(self._driver().scenes(), end="")

    def _events(self) -> None:
        print(self._driver().events(self._args.count), end="")

    def _screenshot(self) -> None:
        print(self._driver().screenshot(self._args.out))

    def _move(self) -> None:
        args = self._args
        print(self._driver().move(args.x, args.y))

    def _scroll(self) -> None:
        args = self._args
        print(self._driver().scroll(args.x, args.y, args.direction, args.notches))

    def _click(self) -> None:
        args = self._args
        print(self._driver().click(args.x, args.y, expect_event=args.expect_event))

    def _click_element(self) -> None:
        args = self._args
        driver = self._driver()
        print(
            driver.click_element(
                args.scene_id, args.element_id, expect_event=args.expect_event
            )
        )

    def _double_click(self) -> None:
        print(self._driver().double_click(self._args.x, self._args.y))

    def _type(self) -> None:
        print(self._driver().type_text(self._args.text))

    def _resize(self) -> None:
        print(self._driver().resize(self._args.width, self._args.height))

    def _key(self) -> None:
        args = self._args
        print(self._driver().key(args.name, expect_event=args.expect_event))
