"""StackCli — one method per demo-stack subcommand."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Callable
from typing import Self, final

from tools.demo_stack.arguments import StackArguments
from tools.demo_stack.driver import StackDriver
from tools.demo_stack.errors import StackError
from tools.demo_stack.launcher import StackLauncher
from tools.demo_stack.registry import StackRegistry
from tools.demo_stack.state import StackState
from tools.demo_stack.stopper import StackStopper


@final
class StackCli:
    """Run one subcommand and return the process exit code."""

    _args: argparse.Namespace
    __slots__ = ("_args",)

    def __new__(cls, args: argparse.Namespace) -> Self:
        self = super().__new__(cls)
        self._args = args
        return self

    @classmethod
    def main(cls, argv: list[str] | None = None) -> int:
        """Parse ``argv``, run the subcommand and report any StackError."""
        cli = cls(StackArguments.parse(argv))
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
            "show": self._show,
            "inspect": self._inspect,
            "scenes": self._scenes,
            "events": self._events,
            "screenshot": self._screenshot,
            "click": self._click,
            "click-element": self._click_element,
            "key": self._key,
        }
        commands[self._args.command]()

    def _driver(self) -> StackDriver:
        return StackDriver(StackState.load(self._args.state))

    def _start(self) -> None:
        print(StackLauncher(self._args.state).start().describe())

    def _stop(self) -> None:
        args = self._args
        if args.all:
            lines = StackRegistry().stop_all()
        elif args.root is not None:
            lines = StackRegistry().stop(args.root)
        else:
            lines = StackStopper(args.state).stop()
        for line in lines:
            print(line)
        self._forget_vanished_stack()
        print("demo stack stopped")

    def _forget_vanished_stack(self) -> None:
        """Drop this checkout's state file once the stack it names is gone."""
        path = self._args.state
        if path.is_file() and not StackState.load(path).root.exists():
            StackState.forget(path)

    def _list(self) -> None:
        for line in StackRegistry().listing():
            print(line)

    def _status(self) -> None:
        print(StackState.load(self._args.state).describe())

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

    def _key(self) -> None:
        args = self._args
        print(self._driver().key(args.name, expect_event=args.expect_event))
