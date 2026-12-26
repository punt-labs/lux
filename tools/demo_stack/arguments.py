"""StackArguments — the demo-stack command line."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import final

REPO = Path(__file__).resolve().parents[2]
DEFAULT_STATE = REPO / ".tmp" / "demo-stack.json"


@final
class StackArguments:
    """Parse argv; no subcommand means ``start``."""

    __slots__ = ()

    @classmethod
    def parse(cls, argv: list[str] | None) -> argparse.Namespace:
        """Return the parsed arguments, with ``command`` always set."""
        args = cls._parser().parse_args(argv)
        if args.command is None:
            args.command = "start"
        return args

    @staticmethod
    def _parser() -> argparse.ArgumentParser:
        parser = argparse.ArgumentParser(prog="demo-stack")
        parser.add_argument("--state", type=Path, default=DEFAULT_STATE)
        sub = parser.add_subparsers(dest="command")
        sub.add_parser("start", help="start Xvfb, Hub and Display (the default)")
        stop = sub.add_parser("stop", help="stop everything and remove the private dir")
        which = stop.add_mutually_exclusive_group()
        which.add_argument(
            "--root",
            type=Path,
            help="stop the stack in this /tmp/lux-demo-* directory, from any checkout",
        )
        which.add_argument(
            "--all",
            action="store_true",
            help="stop every demo stack on this machine",
        )
        sub.add_parser("list", help="list every demo stack on this machine")
        sub.add_parser("status", help="print the stack's addresses")
        again = sub.add_parser("restart", help="restart one child, keeping its files")
        again.add_argument("process", choices=("hub", "display"))
        show = sub.add_parser("show", help="show a scene from a JSON file")
        show.add_argument("scene_id")
        show.add_argument("elements_file", type=Path)
        insp = sub.add_parser("inspect", help="print a scene tree (Hub-side)")
        insp.add_argument("scene_id")
        insp.add_argument("--geometry", action="store_true")
        sub.add_parser("scenes", help="list live scenes")
        events = sub.add_parser("events", help="list recent interaction events")
        events.add_argument("--count", type=int, default=20)
        shot = sub.add_parser("screenshot", help="capture the Xvfb screen to a PNG")
        shot.add_argument("out", type=Path)
        move = sub.add_parser("move", help="move the pointer to window coordinates")
        move.add_argument("x", type=int)
        move.add_argument("y", type=int)
        scroll = sub.add_parser("scroll", help="turn the mouse wheel")
        scroll.add_argument("x", type=int)
        scroll.add_argument("y", type=int)
        scroll.add_argument("direction", choices=("up", "down"))
        scroll.add_argument("--notches", type=int, default=1)
        click = sub.add_parser("click", help="click at window coordinates")
        click.add_argument("x", type=int)
        click.add_argument("y", type=int)
        click.add_argument(
            "--expect-event",
            action="store_true",
            help="fail if the Display records no new event",
        )
        twice = sub.add_parser(
            "double-click", help="double-click at window coordinates"
        )
        twice.add_argument("x", type=int)
        twice.add_argument("y", type=int)
        typed = sub.add_parser("type", help="type text into the focused window")
        typed.add_argument("text")
        sized = sub.add_parser("resize", help="resize the Display window")
        sized.add_argument("width", type=int)
        sized.add_argument("height", type=int)
        elem = sub.add_parser("click-element", help="click an element's center")
        elem.add_argument("scene_id")
        elem.add_argument("element_id")
        elem.add_argument(
            "--expect-event",
            action="store_true",
            help="fail unless the Display records a new event for this element",
        )
        key = sub.add_parser("key", help="press a key (xdotool keysym) via XTEST")
        key.add_argument("name")
        key.add_argument(
            "--expect-event",
            action="store_true",
            help="fail if the Display records no new event",
        )
        return parser
