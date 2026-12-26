"""A command's name is its process name, except for interpreters."""

from __future__ import annotations

import pytest

from punt_lux.pty.invocation import Invocation


@pytest.mark.parametrize(
    ("process", "arguments", "command"),
    [
        ("top", ("top",), "top"),
        ("vim", ("vim", "a.py"), "vim"),
        ("pi", ("pi",), "pi"),
        ("claude", ("claude",), "claude"),
        ("tmux: client", ("tmux",), "tmux"),
        ("python3", ("python3", "deploy.py"), "deploy"),
        ("python3", ("python3", "-u", "-B", "/x/deploy.py", "-c"), "deploy"),
        ("python3.13", ("python3.13", "-W", "ignore", "deploy.py"), "deploy"),
        ("python3", ("python3", "-m", "pytest", "-q"), "pytest"),
        ("python3", ("python3", "-Bm", "http.server"), "http.server"),
        ("python3", ("python3", "-mpytest"), "pytest"),
        ("python3", ("python3", "-c", "print(1)"), "python3"),
        ("python3", ("python3", "-uc", "print(1)"), "python3"),
        ("Python", ("Python", "/x/deploy.py"), "deploy"),
        ("python3", ("python3",), "python3"),
        ("python3", ("python3", "-"), "python3"),
        ("node", ("node", "server.js"), "server"),
        ("node", ("node", "-r", "dotenv/config", "--trace-warnings", "a.mjs"), "a"),
        ("node", ("node", "--require=x", "/usr/bin/npm", "install"), "npm"),
        ("node", ("node", "-e", "1"), "node"),
        ("node", ("node", "--print", "1"), "node"),
        ("bun", ("bun", "run", "build.ts"), "build"),
        ("bun", ("bun", "-e", "1"), "bun"),
        ("python3", ("python3", "--", "-odd.py"), "-odd"),
        ("python3", (), "python3"),
        ("python3", ("python3", "bad\x1b]0;x\x07.py"), "bad]0;x"),
        ("node", ("node", "-pe", "fetch('https://u:TOKEN@h')"), "node"),
        ("node", ("node", "--eval=1", "SECRET-ARG"), "node"),
        ("node", ("node", "--print=1", "SECRET-ARG"), "node"),
        ("node", ("node", "-eSECRET", "SECRET-ARG"), "node"),
        ("node", ("node", "--env-file", "/x/prod.env", "app.js"), "node"),
        ("node", ("node", "--run=build", "SECRET-ARG"), "node"),
        ("node", ("node", "-", "SECRET-ARG"), "node"),
        ("node", ("node", "--enable-source-maps", "dist/main.cjs"), "main"),
        ("bun", ("bun", "exec", "echo SECRET"), "bun"),
        ("bun", ("bun", "--bun", "run", "build.ts"), "build"),
        ("bun", ("bun", "-pe", "SECRET"), "bun"),
        ("python3", ("python3", "-Icprint('SECRET')", "SECRET-ARG"), "python3"),
        ("python3", ("python3", "-", "SECRET-ARG"), "python3"),
        ("bun", ("bun", "install"), "bun"),
        ("bun", ("bun", "test", "--watch"), "bun"),
        ("bun", ("bun", "test", "./a.test.ts"), "bun"),
        ("bun", ("bun", "add", "https://u:TOKEN@h/x.git"), "bun"),
        ("bun", ("bun", "run", "dev"), "dev"),
        ("bun", ("bun", "index.ts"), "index"),
        ("bun", ("bun", "./bin/serve"), "serve"),
    ],
)
def test_the_command_is_named(
    process: str, arguments: tuple[str, ...], command: str
) -> None:
    assert Invocation(process, arguments).command == command


@pytest.mark.parametrize(
    ("arguments", "executable", "command"),
    [
        (("node", "server.js"), "/usr/bin/node", "server"),
        (("/opt/node/bin/node", "server.js"), "", "server"),
        (("nodejs", "server.js"), "/usr/bin/node", "server"),
        (("node", "-pe", "SECRET"), "/usr/bin/node", "node"),
        (("worker", "server.js"), "/usr/bin/worker", "MainThread"),
        ((), "", "MainThread"),
    ],
)
def test_a_main_thread_is_node_only_when_node_started_it(
    arguments: tuple[str, ...], executable: str, command: str
) -> None:
    process = Invocation("MainThread", arguments).runtime(executable)
    assert Invocation(process, arguments).command == command
