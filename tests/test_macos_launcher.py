"""The packaged Lux.app: what the wheel carries, and what its launcher does.

The launcher tests run the committed binary. A small library, loaded with
DYLD_INSERT_LIBRARIES, stands in for three system calls: the alert is written to
a file and never shown, launchctl is a script, and system log lines are kept. The
test copies also carry their own bundle id, so even a call that got past the
library could not reach the real Lux job.
"""

from __future__ import annotations

import hashlib
import json
import os
import plistlib
import shutil
import subprocess
import sys
import venv
import zipfile
from dataclasses import dataclass
from pathlib import Path

import pytest

from tools.build_macos_app import AppBuild

REPO = Path(__file__).resolve().parents[1]
CONTENTS = REPO / "src/punt_lux/macos_app/Contents"
LAUNCHER = CONTENTS / "MacOS/Lux"
TEST_LABEL = "com.punt-labs.lux-launcher-test"
APPROVED_ICON = "2ed3cff7112c71652be37f767be582e8f7638a62a76e705f7577d38da0d13693"

on_macos = pytest.mark.skipif(
    sys.platform != "darwin",
    reason="runs a macOS program or Apple's build tools; the macOS CI job runs it",
)

STAND_INS = r"""
#include <CoreFoundation/CoreFoundation.h>
#include <spawn.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <syslog.h>

#define REPLACE(mine, theirs) \
  __attribute__((used, section("__DATA,__interpose"))) static struct { \
    const void *a, *b; } swap_##mine = {(const void *)mine, (const void *)theirs}

static void note(const char *name, const char *text) {
  char path[2048];
  snprintf(path, sizeof path, "%s/%s", getenv("LUX_TEST_NOTES"), name);
  FILE *out = fopen(path, "a");
  if (!out) abort();
  fprintf(out, "%s\n", text);
  fclose(out);
}

__attribute__((constructor)) static void loaded(void) { note("loaded", "yes"); }

static SInt32 no_alert(CFTimeInterval timeout, CFOptionFlags flags, CFURLRef icon,
    CFURLRef sound, CFURLRef strings, CFStringRef title, CFStringRef message,
    CFStringRef ok, CFStringRef alternate, CFStringRef other, CFOptionFlags *answer) {
  char text[2048];
  CFStringGetCString(title, text, sizeof text, kCFStringEncodingUTF8);
  note("alert", text);
  CFStringGetCString(message, text, sizeof text, kCFStringEncodingUTF8);
  note("alert", text);
  return 0;
}
REPLACE(no_alert, CFUserNotificationDisplayAlert);

static int no_launchctl(pid_t *pid, const char *path,
    const posix_spawn_file_actions_t *actions, const posix_spawnattr_t *attributes,
    char *const argv[], char *const envp[]) {
  /* A framework Python starts itself again with posix_spawn. */
  if (strcmp(path, "/bin/launchctl"))
    return posix_spawn(pid, path, actions, attributes, argv, envp);
  const char *script = getenv("LUX_TEST_LAUNCHCTL");
  return posix_spawn(pid, script, actions, attributes, argv, envp);
}
REPLACE(no_launchctl, posix_spawn);

static void kept_syslog(int priority, const char *format, ...) {
  char text[4096];
  va_list values;
  va_start(values, format);
  vsnprintf(text, sizeof text, format, values);
  va_end(values);
  note("log", text);
}
REPLACE(kept_syslog, syslog);
"""

FAKE_LAUNCHCTL = """#!{python}
import json, os, sys
with open(os.environ["LUX_TEST_NOTES"] + "/launchctl", "a") as out:
    out.write(json.dumps(sys.argv[1:]) + "\\n")
sys.exit(json.loads({codes!r}).get(sys.argv[1], 0))
"""

FAKE_PYTHON = """#!{python}
import json, sys
print(json.dumps(["ran directly", *sys.argv[1:]]))
"""

FAKE_LIBRARY = r"""
#include <stdio.h>
int Py_BytesMain(int argc, char **argv) {
  printf("%s %s %s\n", NAME, argv[0], argv[1]);
  return 7;
}
"""

ASK_PYTHON = """
import json, os, subprocess, sys
show = "import json, os; print(json.dumps(sorted(os.environ)))"
print(json.dumps({
    "prefix": sys.prefix,
    "executable": sys.executable,
    "arguments": sys.argv[1:],
    "process": subprocess.check_output(
        ["/bin/ps", "-o", "ucomm=", "-p", str(os.getpid())], text=True).strip(),
    "environment": sorted(os.environ),
    "child": json.loads(subprocess.check_output([sys.executable, "-c", show])),
}))
sys.exit(5)
"""


def run(*command: str | Path) -> str:
    result = subprocess.run(command, capture_output=True, text=True, check=False)
    assert result.returncode == 0, f"{command}: {result.stdout}{result.stderr}"
    return result.stdout + result.stderr


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def executable(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    path.chmod(0o755)
    return path


@dataclass(frozen=True, slots=True)
class LauncherRig:
    """One private copy of the app, with its own home folder and stand-ins."""

    folder: Path
    stand_ins: Path

    @property
    def launcher(self) -> Path:
        return self.folder / "Lux.app/Contents/MacOS/Lux"

    @property
    def plist(self) -> Path:
        return self.folder / f"home/Library/LaunchAgents/{TEST_LABEL}.plist"

    def write_plist(self) -> None:
        self.plist.parent.mkdir(parents=True)
        self.plist.write_text("the stand-in never reads this")

    def note(self, name: str) -> list[str]:
        path = self.folder / "notes" / name
        return path.read_text().splitlines() if path.exists() else []

    def launchctl_calls(self) -> list[list[str]]:
        return [json.loads(line) for line in self.note("launchctl")]

    def start(
        self, arguments: tuple[str, ...] = (), **exit_codes: int
    ) -> subprocess.CompletedProcess[str]:
        """Start the launcher as launchd does, or with no arguments as a click does."""
        script = FAKE_LAUNCHCTL.format(
            python=sys.executable, codes=json.dumps(exit_codes)
        )
        result = subprocess.run(
            arguments or (str(self.launcher),),
            executable=self.launcher,
            env={
                "HOME": str(self.folder / "home"),
                "PATH": "/usr/bin:/bin",
                "DYLD_INSERT_LIBRARIES": str(self.stand_ins),
                "LUX_TEST_NOTES": str(self.folder / "notes"),
                "LUX_TEST_LAUNCHCTL": str(
                    executable(self.folder / "launchctl", script)
                ),
            },
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        assert self.note("loaded"), "the stand-ins did not load"
        return result


@pytest.fixture(scope="session")
def stand_ins(tmp_path_factory: pytest.TempPathFactory) -> Path:
    folder = tmp_path_factory.mktemp("stand-ins")
    source = folder / "stand_ins.c"
    source.write_text(STAND_INS)
    library = folder / "stand_ins.dylib"
    run(
        "clang",
        "-dynamiclib",
        "-framework",
        "CoreFoundation",
        "-o",
        library,
        source,
    )
    return library


@pytest.fixture
def rig(tmp_path: Path, stand_ins: Path) -> LauncherRig:
    app = tmp_path / "Lux.app"
    shutil.copytree(CONTENTS, app / "Contents")
    info = app / "Contents/Info.plist"
    values = plistlib.loads(info.read_bytes())
    info.write_bytes(plistlib.dumps(values | {"CFBundleIdentifier": TEST_LABEL}))
    run("codesign", "--force", "--sign", "-", app)
    (tmp_path / "home").mkdir()
    (tmp_path / "notes").mkdir()
    return LauncherRig(tmp_path, stand_ins)


# What is committed


def test_the_app_was_rebuilt_after_its_sources_changed() -> None:
    assert AppBuild(REPO).stamp.encode() in LAUNCHER.read_bytes(), (
        "run: uv run python -m tools.build_macos_app"
    )


@pytest.mark.parametrize(
    ("source", "packaged"),
    [("Info.plist", "Info.plist"), ("Lux.icns", "Resources/Lux.icns")],
)
def test_the_app_carries_the_current_file(source: str, packaged: str) -> None:
    assert (CONTENTS / packaged).read_bytes() == (REPO / "macos" / source).read_bytes()


def test_the_icon_is_the_approved_one() -> None:
    assert sha256(REPO / "macos/Lux.icns") == APPROVED_ICON


def test_the_app_is_named_lux_and_shares_the_launchd_label() -> None:
    values = plistlib.loads((CONTENTS / "Info.plist").read_bytes())
    assert values["CFBundleName"] == values["CFBundleDisplayName"] == "Lux"
    assert values["CFBundleExecutable"] == LAUNCHER.name
    assert values["CFBundleIdentifier"] == "com.punt-labs.luxd-display"
    assert values["CFBundleIconFile"] == "Lux"


def test_a_release_does_not_change_the_app() -> None:
    values = plistlib.loads((CONTENTS / "Info.plist").read_bytes())
    assert values["CFBundleVersion"] == "1"
    assert "CFBundleShortVersionString" not in values


@on_macos
@pytest.mark.parametrize("origin", ["committed", "compiled now"])
def test_the_app_is_signed_and_built_for_both_processors(
    origin: str, tmp_path: Path
) -> None:
    app = tmp_path / "Lux.app"
    if origin == "committed":
        shutil.copytree(CONTENTS, app / "Contents")
    else:
        AppBuild(REPO).build(app)
    launcher = app / "Contents/MacOS/Lux"
    run("codesign", "--verify", "--strict", "--all-architectures", app)
    assert set(run("lipo", "-archs", launcher).split()) == {"arm64", "x86_64"}
    versions = [
        line.split() for line in run("vtool", "-show-build", launcher).split("\n")
    ]
    assert [v[1] for v in versions if v[:1] == ["minos"]] == ["14.0", "14.0"]
    assert [v[1] for v in versions if v[:1] == ["sdk"]] == ["15.0", "15.0"]


@pytest.mark.integration
def test_the_wheel_delivers_the_app_unchanged(tmp_path: Path) -> None:
    """Build as a release does: the source archive first, then the wheel from it.

    An integration test because uv may download the build backend.
    """
    run("uv", "build", "--out-dir", tmp_path, REPO)
    (wheel,) = tmp_path.glob("punt_lux-*.whl")
    assert wheel.name.endswith("-py3-none-any.whl")
    prefix = "punt_lux/macos_app/Contents/"
    with zipfile.ZipFile(wheel) as archive:
        packed = {
            entry.filename.removeprefix(prefix): entry
            for entry in archive.infolist()
            if entry.filename.startswith(prefix) and not entry.is_dir()
        }
        committed = {
            str(path.relative_to(CONTENTS)): path
            for path in CONTENTS.rglob("*")
            if path.is_file()
        }
        assert packed.keys() == committed.keys()
        for name, path in committed.items():
            assert archive.read(packed[name]) == path.read_bytes()
    assert packed["MacOS/Lux"].external_attr >> 16 & 0o777 == 0o755


# Started by launchd


@on_macos
def test_python_runs_inside_the_launcher_in_the_right_environment(
    rig: LauncherRig, tmp_path: Path
) -> None:
    home = tmp_path / "env"
    venv.create(home, symlinks=True)
    python = str(home / "bin/python")
    result = rig.start((python, "-c", ASK_PYTHON, "--flag", "two words"))
    assert result.returncode == 5, result.stderr
    seen = json.loads(result.stdout)
    assert seen["process"] == "Lux"
    assert seen["prefix"] == str(home)
    assert seen["executable"] == python
    assert seen["arguments"] == ["--flag", "two words"]
    for names in (seen["environment"], seen["child"]):
        assert [n for n in names if "PYTHON" in n or "PYVENV" in n] == []
    assert rig.note("log") == rig.note("alert") == []


@on_macos
def test_the_display_can_still_set_its_process_title(rig: LauncherRig) -> None:
    """A restart finds the running Display by this title."""
    script = (
        "import os, setproctitle, subprocess; "
        "setproctitle.setproctitle('lux-title-test'); "
        "subprocess.run(['/bin/ps', '-o', 'command=', '-p', str(os.getpid())])"
    )
    result = rig.start((sys.executable, "-c", script))
    assert result.stdout.strip() == "lux-title-test", result.stderr


@on_macos
@pytest.mark.parametrize("library", ["lib/libpython3.99.dylib", "Python"])
def test_the_library_beside_the_linked_python_is_loaded(
    library: str, rig: LauncherRig, tmp_path: Path
) -> None:
    """uv keeps it in lib/; a framework Python, such as Homebrew's, beside bin/."""
    base = tmp_path / "base"
    executable(base / "bin/python3.99", FAKE_PYTHON.format(python=sys.executable))
    source = tmp_path / "library.c"
    source.write_text(FAKE_LIBRARY)
    (base / library).parent.mkdir(exist_ok=True)
    run("clang", "-dynamiclib", '-DNAME="loaded"', "-o", base / library, source)
    link = tmp_path / "env/bin/python"
    link.parent.mkdir(parents=True)
    link.symlink_to(base / "bin/python3.99")
    result = rig.start((str(link), "luxd-display"))
    assert (result.stdout, result.returncode) == (f"loaded {link} luxd-display\n", 7)


@on_macos
@pytest.mark.parametrize("library", ["missing", "unreadable"])
def test_python_runs_directly_when_its_library_does_not_load(
    library: str, rig: LauncherRig, tmp_path: Path
) -> None:
    python = executable(
        tmp_path / "base/bin/python", FAKE_PYTHON.format(python=sys.executable)
    )
    if library == "unreadable":
        (tmp_path / "base/Python").write_text("not a library")
    result = rig.start((str(python), "luxd-display", "--flag"))
    assert json.loads(result.stdout) == ["ran directly", "luxd-display", "--flag"]
    (line,) = rig.note("log")
    assert str(tmp_path / "base/Python") in line
    assert rig.note("alert") == []


@on_macos
def test_a_missing_python_is_reported_once_and_ends_quietly(
    rig: LauncherRig, tmp_path: Path
) -> None:
    link = tmp_path / "env/bin/python"
    link.parent.mkdir(parents=True)
    link.symlink_to(tmp_path / "gone/python3.14")
    result = rig.start((str(link), "luxd-display"))
    assert result.returncode == 0, "launchd restarts a job that exits with an error"
    title, message = rig.note("alert")
    assert title == "Lux could not start"
    assert message == (
        "Lux cannot find its Python. "
        "Reinstall Lux, or move Lux to the Trash to remove it."
    )
    assert any(str(link) in line for line in rig.note("log"))
    assert rig.launchctl_calls() == []


# Started by a click


@on_macos
def test_a_click_starts_the_loaded_job(rig: LauncherRig) -> None:
    rig.write_plist()
    result = rig.start()
    assert result.returncode == 0
    assert rig.launchctl_calls() == [["kickstart", f"gui/{os.getuid()}/{TEST_LABEL}"]]
    assert rig.note("alert") == []


@on_macos
@pytest.mark.parametrize("through", ["its own path", "a symlink"])
def test_running_the_app_by_hand_with_an_argument_acts_as_a_click(
    through: str, rig: LauncherRig, tmp_path: Path
) -> None:
    """The launcher must not take itself for Python and restart itself forever."""
    program = rig.launcher
    if through == "a symlink":
        program = tmp_path / "lux-link"
        program.symlink_to(rig.launcher)
    result = rig.start((str(program), "--help"))
    assert result.returncode == 0
    assert [call[0] for call in rig.launchctl_calls()] == ["kickstart"]
    assert rig.note("log") == rig.note("alert") == []


@on_macos
def test_a_click_loads_a_job_the_user_had_stopped(rig: LauncherRig) -> None:
    rig.write_plist()
    result = rig.start(kickstart=113)
    assert result.returncode == 0
    assert rig.launchctl_calls()[1:] == [
        ["bootstrap", f"gui/{os.getuid()}", str(rig.plist)]
    ]
    assert rig.note("alert") == []


@on_macos
def test_a_click_without_a_plist_says_how_to_install(rig: LauncherRig) -> None:
    result = rig.start(kickstart=113)
    assert result.returncode != 0
    assert [call[0] for call in rig.launchctl_calls()] == ["kickstart"]
    alert = rig.note("alert")
    assert alert[0] == "Lux could not start"
    assert alert[-1] == "lux display install"


@on_macos
def test_a_click_launchd_refuses_says_how_to_restart(rig: LauncherRig) -> None:
    rig.write_plist()
    result = rig.start(kickstart=113, bootstrap=5)
    assert result.returncode != 0
    assert rig.note("alert")[-1] == "lux display restart"
    assert any("bootstrap" in line and "5" in line for line in rig.note("log"))
