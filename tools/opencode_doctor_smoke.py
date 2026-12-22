"""Exercise the installed doctor against isolated host registry responses."""

from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path


def check() -> None:
    """Check that missing and conflicting hosts fail without modifying settings."""
    cli = Path(__file__).resolve().parents[1] / ".venv/bin/lux"
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        env = {"HOME": temp, "PATH": temp, "PUNT_TELEMETRY": "off"}
        for command in ("node", "git"):
            (root / command).symlink_to(shutil.which(command) or command)
        claude = root / "claude"
        claude.write_text("#!/bin/sh\n: > claude-called\nexit 1\n")
        claude.chmod(0o755)
        for reason in (
            "OpenCode CLI",
            "manual Lux MCP",
            "OpenCode registration",
            "disabled entry",
        ):
            result = subprocess.run(
                [cli, "doctor", "--host", "opencode"],
                cwd=root,
                env=env,
                capture_output=True,
                text=True,
                check=False,
                timeout=40,
            )
            expected = "OpenCode registration" if reason == "disabled entry" else reason
            if result.returncode != 1 or expected not in result.stdout:
                raise AssertionError(f"Expected diagnostic: {reason}")
            if "secret-example" in result.stdout + result.stderr:
                raise AssertionError("Leaked configuration")
            if "manual" in reason and "✓ OpenCode compatibility" not in result.stdout:
                raise AssertionError("Bare OpenCode version rejected")
            if (root / "claude-called").exists():
                raise AssertionError("OpenCode probe invoked Claude")
            if (root / ".punt-labs/local/lux/enabled").exists():
                raise AssertionError("Probe enabled a checkout")
            host = root / "opencode"
            if reason == "OpenCode registration":
                host.write_text(
                    host.read_text().replace('"oauth":false', '"disabled":true')
                )
                continue
            if "manual" in reason:
                host.write_text(
                    host.read_text().replace(
                        '"token":"secret-example"',
                        '"type":"remote","url":"http://127.0.0.1:8430/mcp","oauth":false',
                    )
                )
                continue
            host.write_text(
                "#!/bin/sh\ncase $1:$2 in\n"
                "--version:) echo '2.6.4' ;;\n"
                'api:config.get) echo \'[{"info":{"mcp":{"servers":{'
                '"lux":{"token":"secret-example"}}}}}]\' ;;\n'
                "*) echo '[]' ;;\nesac\n"
            )
            host.chmod(0o755)


if __name__ == "__main__":
    check()
