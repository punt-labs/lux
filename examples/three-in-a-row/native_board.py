"""Three in a Row: draw an interactive scene without a game-specific widget."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self

from game import Match

from punt_lux.display.theme.lux_theme import LuxTheme
from punt_lux.wire.operations.render import FrameFlags, FrameSpec, RenderRequest

if TYPE_CHECKING:
    from collections.abc import Mapping

    from punt_lux.display.theme.palette import Rgba

type Element = dict[str, object]
type Point = tuple[float, float]


def colour(role: Rgba) -> str:
    return "#{:02X}{:02X}{:02X}".format(*role.bytes)


def centre(cell: int) -> Point:
    return 62 + 124 * (cell % 3), 116 + 124 * (cell // 3)


def stroke(a: Point, b: Point, ink: str, width: float) -> list[Element]:
    """Round both ends of a line."""
    commands: list[Element] = [
        {"cmd": "line", "p1": a, "p2": b, "color": ink, "thickness": width}
    ]
    commands.extend(
        {
            "cmd": "circle",
            "center": point,
            "radius": width / 2,
            "color": ink,
            "filled": True,
        }
        for point in (a, b)
    )
    return commands


def mark(point: Point, symbol: str, ink: str, scale: float = 1) -> list[Element]:
    if symbol == "O":
        return [
            {
                "cmd": "circle",
                "center": point,
                "radius": 30 * scale,
                "thickness": 9 * scale,
                "color": ink,
            }
        ]
    x, y = point
    d = 25 * scale
    return stroke((x - d, y - d), (x + d, y + d), ink, 10 * scale) + stroke(
        (x - d, y + d), (x + d, y - d), ink, 10 * scale
    )


def text(x: int, y: int, label: str, ink: str) -> Element:
    return {"cmd": "text", "pos": [x, y], "text": label, "color": ink}


class Board:
    """Keep event routing and state private to this game instance."""

    game: Match
    name: str

    def __new__(cls, name: str) -> Self:
        self = super().__new__(cls)
        self.game = Match()
        self.name = name
        return self

    def accept(self, topic: str, payload: Mapping[str, object]) -> bool:
        revision = self.game.revision
        if topic == f"{self.name}.move":
            if (
                payload.get("scene_id"),
                payload.get("element_id"),
                payload.get("kind"),
            ) != (self.name, "board", "value_changed"):
                return False
            for square in self.game.position.moves:
                if payload.get("value") == f"{revision}:{square}":
                    self.game.move(square, revision)
                    return True
            return False
        token = payload.get("revision")
        if type(token) is not int or token != revision:
            return False
        if topic == f"{self.name}.reset":
            self.game.reset()
        elif topic == f"{self.name}.easy":
            self.game.toggle()
        else:
            return False
        return True

    def button(self, action: str, label: str) -> Element:
        return {
            "kind": "button",
            "id": action,
            "label": label,
            "width": 104,
            "height": 32,
            "publish": {
                "topic": f"{self.name}.{action}",
                "payload": {"revision": self.game.revision},
            },
        }

    def canvas(self, theme: str) -> Element:
        palette = LuxTheme.named(theme).palette
        cross, ring, rule, ink = map(
            colour, (palette.link, palette.warning, palette.control, palette.ink)
        )
        score = self.game.score
        commands = mark((11, 25), "X", cross, 0.27) + mark((361, 25), "O", ring, 0.27)
        commands.extend(
            [
                text(31, 18, "YOU", cross),
                text(311, 18, "CPU", ring),
                text(170, 18, f"{score['X']}   :   {score['O']}", ink),
            ]
        )
        for n in (124, 248):
            commands.extend(stroke((n, 56), (n, 424), rule, 3))
            commands.extend(stroke((2, n + 54), (370, n + 54), rule, 3))
        pos = self.game.position
        for i, symbol in enumerate(pos.cells):
            if symbol != "-":
                commands.extend(
                    mark(centre(i), symbol, cross if symbol == "X" else ring)
                )
        if pos.line:
            a, b = pos.line[0], pos.line[-1]
            x, y = centre(a)
            u, v = centre(b)
            dx, dy = (b % 3 - a % 3) * 25, (b // 3 - a // 3) * 25
            commands.extend(stroke((x - dx, y - dy), (u + dx, v + dy), ink, 5))
        canvas: Element = {
            "kind": "draw",
            "id": "board",
            "width": 372,
            "height": 436,
            "commands": commands,
        }
        if pos.moves:
            regions: list[Element] = []
            for square in pos.moves:
                x, y = centre(square)
                regions.append(
                    {
                        "id": f"{self.game.revision}:{square}",
                        "min": [x - 60, y - 60],
                        "max": [x + 60, y + 60],
                    }
                )
            canvas["regions"] = regions
            canvas["handlers"] = [
                {
                    "event": "click",
                    "factory": "noop",
                    "wrap": [{"decorator": "publish", "topics": [f"{self.name}.move"]}],
                }
            ]
        return canvas

    def render(self, theme: str, *, opening: bool = False) -> RenderRequest:
        palette = LuxTheme.named(theme).palette
        result = self.game.position.result
        message = {"X": "YOU WIN", "O": "CPU WINS", "draw": "DRAW", "": "YOUR TURN"}[
            result
        ]
        ink = colour(palette.ok if result == "X" else palette.ink)
        status: Element = {
            "kind": "draw",
            "id": "result",
            "width": 120,
            "height": 36,
            "commands": [text(1, 9, message, ink)],
        }
        footer: Element = {
            "kind": "group",
            "id": "footer",
            "layout": "columns",
            "children": [
                status,
                self.button("easy", "Level: Hard" if self.game.hard else "Level: Easy"),
                self.button("reset", "New game"),
            ],
        }
        return RenderRequest(
            scene_id=self.name,
            title="Three in a Row",
            elements=[self.canvas(theme), footer],
            frame=FrameSpec(
                lifetime="owned",
                end_action="owner",
                flags=FrameFlags(floating=True) if opening else None,
            ),
        )
