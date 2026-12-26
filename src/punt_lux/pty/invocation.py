"""What a running command is called: its process, or the script it interprets."""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import PurePath
from typing import ClassVar

from punt_lux.pty.name_text import NameText


@dataclass(frozen=True, slots=True)
class Invocation:
    """A process name and its argument list."""

    process: str
    arguments: tuple[str, ...]

    # Linux names a tmux client by its process title.
    _RENAMED: ClassVar[dict[str, str]] = {"tmux: client": "tmux"}
    # Node 24 on Linux reports its main thread's name as the process name.
    _MAIN_THREAD: ClassVar[str] = "MainThread"
    # A python option cluster such as ``-Bm``: its first letter that takes a
    # value, and whatever is attached to it.
    _VALUED_LETTER: ClassVar[re.Pattern[str]] = re.compile(
        r"-[^-cmWX]*([cmWX])(.*)", re.DOTALL
    )
    # An option that takes program text on the command line: --eval,
    # --print, or a short cluster such as -pe.
    _JS_EVAL: ClassVar[re.Pattern[str]] = re.compile(
        r"--(eval|print)(=.*)?|-[^-]*[ep].*", re.DOTALL
    )
    _SCRIPT_SUFFIXES: ClassVar[frozenset[str]] = frozenset(
        {".js", ".mjs", ".cjs", ".ts", ".mts", ".cts", ".jsx", ".tsx"}
    )
    # Options whose value is the next argument.
    _NODE_VALUED: ClassVar[frozenset[str]] = frozenset(
        {"-r", "-C", "--require", "--import", "--loader", "--conditions"}
    )

    @property
    def is_interpreter(self) -> bool:
        """Whether the process is one that runs a script given to it."""
        return self.process in ("node", "bun") or self._is_python

    @property
    def may_run_script(self) -> bool:
        """Whether the arguments are needed to say what is running."""
        return self.is_interpreter or self.process == self._MAIN_THREAD

    def runtime(self, executable: str) -> str:
        """Return the process name, as ``node`` for a main thread Node started.

        Other programs may call a thread the same, so the executable or the
        first argument must say Node.
        """
        if self.process != self._MAIN_THREAD:
            return self.process
        started = (executable, *self.arguments[:1])
        is_node = any(PurePath(path).name == "node" for path in started)
        return "node" if is_node else self.process

    @property
    def command(self) -> str:
        """The script or module an interpreter runs, else the process's name."""
        process = self._RENAMED.get(self.process, self.process)
        if self.is_interpreter:
            rest = iter(self.arguments[1:])
            found = self._python(rest) if self._is_python else self._javascript(rest)
            return NameText(found).name or NameText(process).name
        return NameText(process).name

    @property
    def _is_python(self) -> bool:
        return self.process.lower().startswith("python")

    def _python(self, rest: Iterator[str]) -> str:
        """Return the module or script stem among ``rest``; ``""`` when neither."""
        for argument in rest:
            if argument == "--":
                return self._stem(next(rest, ""))
            if argument == "-":
                return ""
            if argument == "--check-hash-based-pycs":
                next(rest, "")
            elif valued := self._VALUED_LETTER.fullmatch(argument):
                letter, attached = valued.groups()
                value = attached or next(rest, "")
                if letter in "cm":
                    return value if letter == "m" else ""
            elif not argument.startswith("-"):
                return self._stem(argument)
        return ""

    def _javascript(self, rest: Iterator[str]) -> str:
        """Return the script stem among rest; "" when none is certain.

        An unrecognised option may take the next argument as its value, which can
        be a secret, so only a script file is trusted there.
        """
        unsure = after_run = False
        for argument in rest:
            if argument == "--":
                return self._stem(next(rest, ""))
            if self._runs_text(argument):
                return ""
            if argument in self._NODE_VALUED:
                next(rest, "")
                unsure = False
            elif argument.startswith("-"):
                unsure = argument.partition("=")[0] not in self._NODE_VALUED
            elif (self.process, argument, after_run) != ("bun", "run", False):
                return self._script(argument, unsure=unsure, after_run=after_run)
            else:
                after_run = True
        return ""

    def _runs_text(self, argument: str) -> bool:
        """Whether what follows argument is program text rather than a file."""
        if argument == "-" or (self.process == "bun" and argument == "exec"):
            return True
        return self._JS_EVAL.fullmatch(argument) is not None

    def _script(self, path: str, *, unsure: bool, after_run: bool) -> str:
        # Without ``run``, a bare word after bun is one of its own subcommands.
        subcommand = self.process == "bun" and not after_run and "/" not in path
        is_script = PurePath(path).suffix in self._SCRIPT_SUFFIXES
        if not is_script and (unsure or subcommand):
            return ""
        return self._stem(path)

    @staticmethod
    def _stem(path: str) -> str:
        return PurePath(path).stem
