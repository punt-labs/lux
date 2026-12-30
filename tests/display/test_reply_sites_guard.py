"""Every reply the display makes reaches ``Handoff.reply``, found structurally.

A Hub waits on each reply it is owed, so a reply the render thread makes
must go to the connection thread, which sends it or ends the connection, and must
never be built and dropped. The render thread has one door for replies,
``Handoff.reply``, and one for interactions, ``Handoff.offer``; it never writes a byte
to a client. This guard reads the sources for the rest. The reply kinds are not
listed: they are every message the display constructs, less the kinds its interaction
sender sends. A reply is *made* by constructing one or by calling a function that
returns one (found by fixpoint, not named), and every value so made must either go
straight into ``reply`` or be returned to a caller, which is then held to the same
rule; anything else drops it or sends it another way. The doors belong to one
:class:`Handoff`; a second construction of ``Reply`` or ``Interaction`` anywhere in the
render side is a second set of doors, so the guard counts constructions the way the
other capabilities' guards do. The guard fails on planted violations, so it cannot
pass by checking nothing.
"""

from __future__ import annotations

import ast
import inspect
from pathlib import Path
from typing import Self, final, get_args

import pytest

from punt_lux.wire.model import QueryRequest, QueryResponse
from punt_lux.wire.model.messages.message_unions import DisplayMessage
from tests.class_references import ClassReferences, aliased_constructions
from tools.source_tree import SourceTree

_SRC = Path(__file__).resolve().parents[2] / "src"
_DISPLAY = _SRC / "punt_lux" / "display"
_DOOR_OWNER = "punt_lux.display.handoff"
_DOOR_HOME = "handoff"
_DOOR_TYPES = ("Reply", "Interaction")
_EVENT_SENDER = "interaction_delivery"
_REPLY_DOOR = "reply"
_EVENT_DOOR = "offer"
# Writing a byte to a client belongs to the connection thread alone.
_TRANSMITS = frozenset({"sendall", "_transmit"})

type _Func = ast.FunctionDef | ast.AsyncFunctionDef


def _functions(tree: ast.AST) -> list[_Func]:
    return [
        n
        for n in ast.walk(tree)
        if isinstance(n, ast.FunctionDef | ast.AsyncFunctionDef)
    ]


def _is_a_request(receiver: ast.expr) -> bool:
    if isinstance(receiver, ast.Attribute):
        return receiver.attr == "request"
    return isinstance(receiver, ast.Name) and receiver.id == "request"


def _callee(call: ast.Call) -> str:
    fn = call.func
    if isinstance(fn, ast.Attribute):
        # ``answered`` and ``failed`` are common words; only a request's build a reply.
        if fn.attr in _QUERY_BUILDERS and not _is_a_request(fn.value):
            return ""
        return fn.attr
    return fn.id if isinstance(fn, ast.Name) else ""


def _parents(root: ast.AST) -> dict[int, ast.AST]:
    return {
        id(child): node
        for node in ast.walk(root)
        for child in ast.iter_child_nodes(node)
    }


@final
class ReplyMakers:
    """The names that make a reply: its classes, and every function that returns one."""

    _names: frozenset[str]
    __slots__ = ("_names",)

    def __new__(cls, replies: frozenset[str], sources: dict[str, str]) -> Self:
        self = super().__new__(cls)
        makers = set(replies)
        if QueryResponse.__name__ in replies:
            makers |= _QUERY_BUILDERS
        # Each module's own spellings of a reply class count as makers in that module.
        modules = [
            (
                {
                    alias
                    for reply in replies
                    for alias in ClassReferences(src, reply).aliases
                },
                _functions(ast.parse(src)),
            )
            for src in sources.values()
        ]
        grown = True
        while grown:
            grown = False
            for spelled, funcs in modules:
                for func in funcs:
                    if func.name not in makers and cls._returns_a_reply(
                        func, makers | spelled
                    ):
                        makers.add(func.name)
                        grown = True
        self._names = frozenset(makers)
        return self

    @property
    def names(self) -> frozenset[str]:
        """Every class and function whose call makes a reply."""
        return self._names

    @staticmethod
    def _returns_a_reply(func: _Func, makers: set[str]) -> bool:
        bound = _reply_vars(func, makers)
        return any(
            isinstance(n, ast.Return)
            and n.value is not None
            and _holds_a_reply(n.value, makers, bound)
            for n in ast.walk(func)
        )


def _holds_a_reply(expr: ast.AST, makers: set[str], bound: set[str]) -> bool:
    """Whether ``expr`` is, or holds, a made reply or a name bound to one."""
    return any(
        (isinstance(n, ast.Call) and _callee(n) in makers)
        or (isinstance(n, ast.Name) and n.id in bound)
        for n in ast.walk(expr)
    )


def _reply_vars(func: _Func, makers: set[str]) -> set[str]:
    """Names the function binds directly from a made reply."""
    bound: set[str] = set()
    for node in ast.walk(func):
        target, value = None, None
        if isinstance(node, ast.Assign) and len(node.targets) == 1:
            target, value = node.targets[0], node.value
        elif isinstance(node, ast.AnnAssign) and node.value is not None:
            target, value = node.target, node.value
        if (
            isinstance(target, ast.Name)
            and isinstance(value, ast.Call)
            and _callee(value) in makers
        ):
            bound.add(target.id)
    return bound


@final
class ReplySiteScan:
    """Finds, in display sources, the sends and constructions that break the rule."""

    _replies: frozenset[str]
    _makers: frozenset[str]
    __slots__ = ("_makers", "_replies")

    def __new__(
        cls, replies: frozenset[str], makers: frozenset[str] | None = None
    ) -> Self:
        self = super().__new__(cls)
        self._replies = replies
        self._makers = replies if makers is None else makers
        return self

    def violations(self, source: str, module: str) -> list[str]:
        """Return what ``source`` (display module ``module``) does that it must not."""
        found: list[str] = []
        tree = ast.parse(source)
        spelled = self._spellings(source)
        for func in _functions(tree):
            found += self._doors(func, module)
            found += self._fates(func, module, spelled)
        if module == _EVENT_SENDER:
            found += [
                f"{module}: names the reply {name}"
                for name in sorted(self._names(tree) & (self._replies | spelled))
            ]
        return found

    def _spellings(self, source: str) -> frozenset[str]:
        """The local names ``source`` binds to a reply class: renames, not new kinds."""
        return frozenset(
            alias
            for reply in self._replies
            for alias in ClassReferences(source, reply).aliases
        )

    @staticmethod
    def _doors(func: _Func, module: str) -> list[str]:
        called = {_callee(c) for c in ast.walk(func) if isinstance(c, ast.Call)}
        found: list[str] = []
        if _EVENT_DOOR in called and module != _EVENT_SENDER:
            found.append(
                f"{module}.{func.name}: {_EVENT_DOOR} outside the event sender"
            )
        if called & _TRANSMITS:
            found.append(f"{module}.{func.name}: writes to a client outside the doors")
        return found

    def _fates(self, func: _Func, module: str, spelled: frozenset[str]) -> list[str]:
        """Every made reply must go into ``reply`` or be returned."""
        makers = set(self._makers) | spelled
        parent = _parents(func)
        bound = _reply_vars(func, makers)
        found: list[str] = []
        for call in ast.walk(func):
            if not (isinstance(call, ast.Call) and _callee(call) in makers):
                continue
            if self._lands(call, parent, func, bound, makers):
                continue
            found.append(
                f"{module}.{func.name}: {_callee(call)} is made and never replied"
            )
        return found

    @staticmethod
    def _lands(
        node: ast.AST,
        parent: dict[int, ast.AST],
        func: _Func,
        bound: set[str],
        makers: set[str],
    ) -> bool:
        """Whether the value made at ``node`` reaches a reply door or a return."""
        up = parent.get(id(node))
        while up is not None and up is not func:
            if isinstance(up, ast.Call) and _callee(up) == _REPLY_DOOR:
                return True
            if isinstance(up, ast.Return):
                return True
            if isinstance(up, ast.Assign | ast.AnnAssign):
                targets = up.targets if isinstance(up, ast.Assign) else [up.target]
                names = {t.id for t in targets if isinstance(t, ast.Name)}
                return bool(names & bound) and ReplySiteScan._var_lands(
                    names, func, makers
                )
            if isinstance(up, ast.stmt):
                return False
            up = parent.get(id(up))
        return False

    @staticmethod
    def _var_lands(names: set[str], func: _Func, makers: set[str]) -> bool:
        """Whether a name bound to a reply is handed on, or made into another reply.

        Handed on is into a door or a return. Made into another is read into the
        arguments of a call that makes a reply (a query's answer turned into the
        introspection response), and that reply is held to the rule in its turn.
        """
        for node in ast.walk(func):
            door = isinstance(node, ast.Call) and _callee(node) == _REPLY_DOOR
            ret = isinstance(node, ast.Return) and node.value is not None
            made = isinstance(node, ast.Call) and _callee(node) in makers
            if not (door or ret or made):
                continue
            used = {n.id for n in ast.walk(node) if isinstance(n, ast.Name)}
            if used & names:
                return True
        return False

    @staticmethod
    def _names(tree: ast.AST) -> set[str]:
        return {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}


def _display_sources(*, with_connection: bool = False) -> dict[str, str]:
    """The display's sources; the connection package owns its own writers.

    It is left out of the scan by default: tests/display/connection proves the one
    ClientWriter per socket. It is in when the reply kinds are derived, because the
    connection thread makes the accept and the pong.
    """
    return {
        p.stem: p.read_text(encoding="utf-8")
        for p in _DISPLAY.rglob("*.py")
        if with_connection or "connection" not in p.relative_to(_DISPLAY).parts[:-1]
    }


def _constructions_of(source: str, name: str) -> int:
    """How many calls in ``source`` build a ``name``, however it was reached."""
    return ClassReferences(source, name).constructions()


# A query builds its own answers, so a call of one of these makes a reply too.
_QUERY_BUILDERS = frozenset(
    name
    for name, member in vars(QueryRequest).items()
    if inspect.isfunction(member)
    and inspect.signature(member).return_annotation == QueryResponse.__name__
)


def _asks_a_query_to_answer(source: str) -> bool:
    return any(
        isinstance(n, ast.Call) and _callee(n) in _QUERY_BUILDERS
        for n in ast.walk(ast.parse(source))
    )


def _reply_names(sources: dict[str, str]) -> frozenset[str]:
    wire = {cls.__name__ for cls in get_args(DisplayMessage)}
    built = {
        name
        for source in sources.values()
        for name in wire
        if _constructions_of(source, name)
    }
    if any(_asks_a_query_to_answer(source) for source in sources.values()):
        built.add(QueryResponse.__name__)
    events = {
        name
        for name in wire
        if ClassReferences(sources[_EVENT_SENDER], name).mentioned()
    }
    return frozenset(built - events)


class TestEveryReplySiteGoesThroughReplyToClient:
    def test_the_replies_the_display_makes_are_derived_not_listed(self) -> None:
        replies = _reply_names(_display_sources(with_connection=True))

        assert {"AcceptedMessage", "PongMessage", "QueryResponse"} <= replies
        assert "RemoteEventHandlerInvocation" not in replies

    def test_the_functions_that_return_a_reply_are_found_by_fixpoint(self) -> None:
        sources = _display_sources()

        makers = ReplyMakers(
            _reply_names(_display_sources(with_connection=True)), sources
        ).names

        assert "_failed_screenshot" in makers  # ScreenshotQueue builds its own reply

    def test_no_display_module_replies_any_other_way(self) -> None:
        sources = _display_sources()
        replies = _reply_names(_display_sources(with_connection=True))
        scan = ReplySiteScan(replies, ReplyMakers(replies, sources).names)

        offenders = [
            v for name, src in sources.items() for v in scan.violations(src, name)
        ]

        assert offenders == []


class TestAQueryAnswerThatIsDroppedIsFound:
    def test_an_answer_a_request_built_and_nobody_sent(self) -> None:
        planted = "def f(request):\n    request.answered({})\n"
        replies = _reply_names(_display_sources(with_connection=True))
        scan = ReplySiteScan(replies, ReplyMakers(replies, _display_sources()).names)

        assert scan.violations(planted, "planted") == [
            "planted.f: answered is made and never replied"
        ]


class TestTheDoorsHaveOneOwner:
    @pytest.mark.parametrize("door", _DOOR_TYPES)
    def test_each_door_value_is_built_only_by_the_handoff(self, door: str) -> None:
        built = {
            path.relative_to(_SRC.parent).as_posix(): count
            for name, path in SourceTree(_SRC).modules().items()
            if name.startswith("punt_lux.display.")
            and ".connection." not in name
            and (count := _constructions_of(path.read_text(encoding="utf-8"), door))
        }

        assert built == {f"src/{_DOOR_OWNER.replace('.', '/')}.py": 1}

    def test_a_second_construction_is_counted_in_every_spelling(self) -> None:
        for planted in (
            "def f(host):\n    return Reply(host)\n",
            "def f(host):\n    return outbound.Reply(host)\n",
            *aliased_constructions("punt_lux.display.connection.outbound", "Reply"),
        ):
            assert _constructions_of(planted, "Reply") == 1, planted

    def test_an_aliased_name_that_is_not_the_door_is_not_counted(self) -> None:
        planted = (
            "from punt_lux.display.connection.outbound import Other as C\n"
            "def f(host):\n    return C(host)\n"
        )

        assert _constructions_of(planted, "Reply") == 0

    def test_a_module_that_only_annotates_the_door_builds_none(self) -> None:
        planted = "def f(reply: Reply) -> None:\n    reply.go()\n"

        assert _constructions_of(planted, "Reply") == 0


class TestTheGuardFailsOnAPlantedViolation:
    _SCAN = ReplySiteScan(
        frozenset({"AcceptedMessage", "PongMessage", "QueryResponse"})
    )

    def test_a_reply_sent_with_send_to_client(self) -> None:
        planted = (
            "def handle(self, sock):\n"
            "    self._handoff.offer(sock, AcceptedMessage(seq=1))\n"
        )

        assert self._SCAN.violations(planted, "render_loop") != []

    def test_an_aliased_reply_built_and_dropped(self) -> None:
        for planted in (
            (
                "from punt_lux.wire.model import PongMessage as P\n"
                "def handle(self, sock, msg):\n    P(ts=msg.ts)\n"
            ),
            (
                "import punt_lux.wire.model as proto\nC = proto.PongMessage\n"
                "def handle(self, sock, msg):\n    C(ts=msg.ts)\n"
            ),
            (
                "import punt_lux.wire.model as proto\n"
                "def handle(self, sock, msg):\n    proto.PongMessage(ts=msg.ts)\n"
            ),
        ):
            assert self._SCAN.violations(planted, "render_loop") != [], planted

    def test_an_aliased_reply_that_lands_is_clean(self) -> None:
        planted = (
            "from punt_lux.wire.model import PongMessage as P\n"
            "def handle(self, sock, msg):\n"
            "    self._handoff.reply(sock, P(ts=msg.ts))\n"
        )

        assert self._SCAN.violations(planted, "render_loop") == []

    def test_an_aliased_reply_is_found_as_one_the_display_makes(self) -> None:
        planted = {
            _EVENT_SENDER: "def f():\n    pass\n",
            "x": (
                "from punt_lux.wire.model import PongMessage as P\n"
                "def f():\n    P(ts=1)\n"
            ),
        }

        assert "PongMessage" in _reply_names(planted)

    def test_a_reply_built_and_never_sent(self) -> None:
        planted = "def handle(self, sock):\n    AcceptedMessage(seq=1)\n"

        assert self._SCAN.violations(planted, "render_loop") != []

    def test_a_reply_built_and_dropped_beside_an_unrelated_return(self) -> None:
        # The early ``return`` is not the reply's: it must not excuse the drop.
        planted = (
            "def _handle_ping(self, sock, msg):\n"
            "    if sock is None:\n"
            "        return\n"
            "    PongMessage(ts=msg.ts)\n"
        )

        assert self._SCAN.violations(planted, "render_loop") != []

    def test_a_reply_written_to_the_socket_directly(self) -> None:
        planted = (
            "def handle(self, sock):\n"
            "    sock.sendall(encode_message(QueryResponse(method='m')))\n"
            "    return None\n"
        )

        assert self._SCAN.violations(planted, "render_loop") != []

    def test_a_reply_bound_to_a_name_and_dropped(self) -> None:
        planted = (
            "def handle(self, sock, msg):\n"
            "    pong = PongMessage(ts=msg.ts)\n"
            "    self._log.debug('built %s', pong)\n"
        )

        assert self._SCAN.violations(planted, "render_loop") != []

    def test_a_reply_read_into_another_reply_that_lands_is_clean(self) -> None:
        planted = (
            "def handle(self, sock, msg):\n"
            "    answer = QueryResponse(method='m')\n"
            "    pong = PongMessage(ts=answer.ts)\n"
            "    self._handoff.reply(sock, pong)\n"
        )

        assert self._SCAN.violations(planted, "render_loop") == []

    def test_an_aliased_reply_built_in_a_helper_that_returns_it_is_a_maker(
        self,
    ) -> None:
        planted = (
            "from punt_lux.wire.model import PongMessage as P\n"
            "def make(ts):\n    return P(ts=ts)\n"
            "def handle(self, sock, msg):\n    make(msg.ts)\n"
        )
        replies = self._SCAN._replies

        makers = ReplyMakers(replies, {"x": planted}).names
        scan = ReplySiteScan(replies, makers)

        assert "make" in makers
        assert scan.violations(planted, "render_loop") != []

    def test_a_reply_a_caller_discards(self) -> None:
        makers = frozenset(
            {"AcceptedMessage", "PongMessage", "QueryResponse", "_failed_screenshot"}
        )
        scan = ReplySiteScan(self._SCAN._replies, makers)
        planted = "def handle(self, sock):\n    self._failed_screenshot(exc)\n"

        assert scan.violations(planted, "render_loop") != []

    def test_a_reply_a_caller_hands_to_the_door_is_clean(self) -> None:
        makers = frozenset(
            {"AcceptedMessage", "PongMessage", "QueryResponse", "_failed_screenshot"}
        )
        scan = ReplySiteScan(self._SCAN._replies, makers)
        planted = (
            "def handle(self, sock):\n"
            "    self._handoff.reply(sock, self._failed_screenshot(exc))\n"
        )

        assert scan.violations(planted, "render_loop") == []

    def test_a_writing_of_a_byte_outside_the_doors(self) -> None:
        planted = (
            "def handle(self, sock, msg):\n    self._listener._transmit(sock, msg)\n"
        )

        assert self._SCAN.violations(planted, "render_loop") != []

    def test_a_reply_named_by_the_event_sender(self) -> None:
        planted = "def deliver(self, sock):\n    self.offer(sock, AcceptedMessage)\n"

        assert self._SCAN.violations(planted, _EVENT_SENDER) != []

    def test_a_reply_sent_with_reply_is_clean(self) -> None:
        planted = (
            "def handle(self, sock):\n"
            "    self._handoff.reply(sock, AcceptedMessage(1))\n"
        )

        assert self._SCAN.violations(planted, "render_loop") == []

    def test_a_reply_bound_then_replied_is_clean(self) -> None:
        planted = (
            "def handle(self, sock, msg):\n"
            "    pong = PongMessage(ts=msg.ts)\n"
            "    self._handoff.reply(sock, pong)\n"
        )

        assert self._SCAN.violations(planted, "render_loop") == []

    def test_a_reply_returned_to_the_caller_is_clean(self) -> None:
        planted = "def capture(self):\n    return QueryResponse(method='m')\n"

        assert self._SCAN.violations(planted, "render_loop") == []

    def test_no_render_side_function_writes_a_byte(self) -> None:
        planted = (
            "def reply(self, sock, msg):\n"
            "    self._transmit(sock, msg)\n"
            "def offer(self, sock, msg):\n"
            "    return sock.sendall(msg)\n"
        )

        assert len(self._SCAN.violations(planted, "handoff")) == 2
