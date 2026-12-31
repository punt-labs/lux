"""Build the original pytest command and targeted reruns."""

from __future__ import annotations

from typing import ClassVar, Self, final


@final
class PytestCommand:
    """Keep the caller's options when failures replace the original targets."""

    _VALUE_OPTIONS: ClassVar[frozenset[str]] = frozenset(
        {
            "-W",
            "-c",
            "-k",
            "-m",
            "-o",
            "-p",
            "-r",
            "--assert",
            "--basetemp",
            "--capture",
            "--code-highlight",
            "--color",
            "--confcutdir",
            "--config-file",
            "--deselect",
            "--doctest-glob",
            "--doctest-report",
            "--durations",
            "--durations-min",
            "--ignore",
            "--ignore-glob",
            "--import-mode",
            "--junit-xml",
            "--junit-prefix",
            "--junitprefix",
            "--junitxml",
            "--last-failed-no-failures",
            "--lfnf",
            "--log-auto-indent",
            "--log-cli-date-format",
            "--log-cli-format",
            "--log-cli-level",
            "--log-date-format",
            "--log-disable",
            "--log-file",
            "--log-file-date-format",
            "--log-file-format",
            "--log-file-level",
            "--log-file-mode",
            "--log-format",
            "--log-level",
            "--max-warnings",
            "--maxfail",
            "--override-ini",
            "--pastebin",
            "--pdbcls",
            "--pythonwarnings",
            "--report-chars",
            "--rootdir",
            "--show-capture",
            "--tb",
            "--verbosity",
        }
    )
    __slots__ = ("_args",)
    _args: tuple[str, ...]

    def __new__(cls, args: tuple[str, ...]) -> Self:
        """Remember the original pytest arguments."""
        self = super().__new__(cls)
        self._args = args
        return self

    def argv(self, selectors: tuple[str, ...]) -> tuple[str, ...]:
        """Return argv for the full run or just the selected pytest node IDs."""
        args = (*self._options(), "--", *selectors) if selectors else self._args
        return ("pytest", "-vv", "--tb=short", "--color=no", *args)

    def _options(self) -> tuple[str, ...]:
        options: list[str] = []
        args = iter(self._args)
        for arg in args:
            if arg == "--":
                break
            if arg.startswith("-") and arg != "-":
                options.append(arg)
                if arg in self._VALUE_OPTIONS:
                    value = next(args, None)
                    if value is not None:
                        options.append(value)
        return tuple(options)
