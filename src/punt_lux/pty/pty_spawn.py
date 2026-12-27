"""forkpty creates the terminal child's session, process group and controlling PTY."""

from __future__ import annotations

import contextlib
import fcntl
import os
import pty
import signal
from collections.abc import Callable, Mapping, Sequence
from typing import Never

from punt_lux.pty.environment import NO_EXTRA_ENVIRONMENT, user_environment
from punt_lux.pty.terminal_child import TerminalChild


class PtySpawn:
    @staticmethod
    def start(
        argv: Sequence[str],
        environment: Mapping[str, str] = NO_EXTRA_ENVIRONMENT,
        directory: str = "",
        failed: Callable[[], None] = lambda: None,
    ) -> tuple[TerminalChild, int]:
        """Fork ``argv`` on a PTY; the child calls ``failed`` if it runs nothing."""
        env = user_environment(environment)
        command = list(argv)
        pid, fd = pty.fork()
        if pid == 0:
            PtySpawn._exec(command, env, directory, failed)
        # A master arrives inheritable: a later program would hold it, read this
        # terminal's output and keep it from hanging up when the daemon lets go.
        fcntl.fcntl(fd, fcntl.F_SETFD, fcntl.FD_CLOEXEC)
        return TerminalChild(pid), fd

    @staticmethod
    def _exec(
        argv: list[str],
        env: dict[str, str],
        directory: str = "",
        failed: Callable[[], None] = lambda: None,
    ) -> Never:
        try:
            if directory:
                PtySpawn._enter(directory, env, failed)
            else:
                PtySpawn._enter_home(env)
            # Python ignores these two, and the program would inherit that.
            signal.signal(signal.SIGPIPE, signal.SIG_DFL)
            signal.signal(signal.SIGXFSZ, signal.SIG_DFL)
            os.execvpe(argv[0], argv, env)  # noqa: S606 -- explicitly requested argv
        except (OSError, ValueError, TypeError) as error:
            failed()  # the fork keeps the pipe read, so no SIGPIPE here
            PtySpawn._warn(f"exec failed: {error}")
        finally:
            os._exit(127)

    @staticmethod
    def _enter(directory: str, env: dict[str, str], failed: Callable[[], None]) -> None:
        """Start in ``directory`` or not at all.

        A program started in the wrong directory can act on the wrong files, so
        a failure here ends the child with status 127.
        """
        try:
            os.chdir(directory)
        except OSError as error:
            failed()
            PtySpawn._warn(f"cannot start in {directory}: {error.strerror}")
            os._exit(127)
        env["PWD"] = directory

    @staticmethod
    def _enter_home(env: dict[str, str]) -> None:
        """Start the shell in the user's home, not luxd-pty's cwd.

        launchd services start at /, so without this the shell opens there. On
        success the child's ``PWD`` is updated to match, so a directly launched
        command reads the real directory rather than the daemon's inherited
        one. A missing or unusable HOME is reported to the terminal and the
        shell starts in the inherited cwd rather than failing to launch at all.
        """
        home = env.get("HOME")
        if home is None:
            PtySpawn._warn("HOME not set; starting shell in inherited cwd")
            return
        try:
            os.chdir(home)
        except OSError as error:
            PtySpawn._warn(f"cd to HOME failed, starting in inherited cwd: {error}")
        else:
            env["PWD"] = home

    @staticmethod
    def _warn(message: str) -> None:
        """Write a notice to the child's PTY slave (fd 2), the user's terminal."""
        with contextlib.suppress(OSError):
            os.write(2, f"{message}\n".encode("utf-8", "replace"))
