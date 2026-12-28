"""Markdown reads a file or opens a connection only when its element says so."""

from __future__ import annotations

import http.server
import socket
import threading
import time
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

from punt_lux.display.image_downloads import ImageDownloads
from punt_lux.display.markdown_files import MarkdownFiles
from punt_lux.display.markdown_reports import MarkdownReports
from punt_lux.display.pinned_fetch import PinnedFetch
from punt_lux.wire.model.elements.markdown_option_groups import MarkdownSources

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator

    import imgui_bundle


class _Recorded:
    """The reports an element's markdown made."""

    def __init__(self) -> None:
        self.entries: list[tuple[str, str, str]] = []
        self.reports = MarkdownReports(
            lambda severity, message, context: self.entries.append(
                (severity, message, context)
            )
        )

    def files(self, root: Path) -> MarkdownFiles:
        return MarkdownFiles(MarkdownSources(files_root=str(root)), self.reports, "doc")


@pytest.fixture
def root(tmp_path: Path) -> Path:
    (tmp_path / "chart.png").write_bytes(b"\x89PNG")
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "deep.jpg").write_bytes(b"jpg")
    (tmp_path / "intro.md").write_text("# Intro\n", encoding="utf-8")
    (tmp_path / "circle.py").write_text("# ::md Area\n", encoding="utf-8")
    (tmp_path / "secret.key").write_text("k", encoding="utf-8")
    return tmp_path


def _answering(
    resolutions: Iterator[str],
) -> Callable[..., list[tuple[int, int, int, str, tuple[str, int]]]]:
    def resolve(
        *_args: object, **_kwargs: object
    ) -> list[tuple[int, int, int, str, tuple[str, int]]]:
        return [(socket.AF_INET, 1, 6, "", (next(resolutions), 80))]

    return resolve


def _giving_bytes(_fetch: PinnedFetch, _url: str) -> bytes:
    return b"bytes"


def _giving_nothing(_fetch: PinnedFetch, _url: str) -> bytes:
    return b""


def test_a_root_that_holds_the_home_directory_reads_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = tmp_path / "users" / "me"
    home.mkdir(parents=True)
    (tmp_path / "chart.png").write_bytes(b"png")
    monkeypatch.setenv("HOME", str(home))
    # A link is how a root holding the home gets past the element's own check.
    (tmp_path.parent / f"{tmp_path.name}-link").symlink_to(tmp_path)
    recorded = _Recorded()
    files = recorded.files(tmp_path.parent / f"{tmp_path.name}-link")
    assert [files.image("chart.png"), files.image("chart.png")] == [None, None]
    refusal = (
        "markdown file 'chart.png' is refused: "
        "sources.files_root holds the home directory"
    )
    assert [e[1] for e in recorded.entries] == [refusal]


def test_a_symlink_to_the_filesystem_root_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    link = tmp_path / "everything"
    link.symlink_to("/")
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    assert _Recorded().files(link).text("/etc/hostname") is None


def test_an_image_below_the_root_is_found(root: Path) -> None:
    assert _Recorded().files(root).image("sub/deep.jpg") == root / "sub" / "deep.jpg"


def test_an_image_outside_the_root_is_refused_and_recorded_once(root: Path) -> None:
    seen = _Recorded()
    files = seen.files(root / "sub")
    assert files.image("../chart.png") is None
    assert files.image("../chart.png") is None
    assert seen.entries == [
        (
            "warning",
            "markdown file '../chart.png' is outside sources.files_root",
            "markdown:doc",
        )
    ]


def test_an_absolute_path_is_refused(root: Path) -> None:
    assert _Recorded().files(root / "sub").image(str(root / "chart.png")) is None


def test_a_symlink_out_of_the_root_is_refused(
    root: Path, tmp_path_factory: pytest.TempPathFactory
) -> None:
    outside = tmp_path_factory.mktemp("outside")
    (outside / "x.png").write_bytes(b"png")
    (root / "sub" / "link.png").symlink_to(outside / "x.png")
    assert _Recorded().files(root).image("sub/link.png") is None


def test_a_file_that_is_not_an_image_says_so(root: Path) -> None:
    seen = _Recorded()
    assert seen.files(root).image("circle.py") is None
    assert "is not a supported file type" in seen.entries[0][1]


def test_a_missing_image_says_so(root: Path) -> None:
    seen = _Recorded()
    assert seen.files(root).image("nope.png") is None
    assert "was not found" in seen.entries[0][1]


def test_an_oversized_image_is_refused(root: Path) -> None:
    (root / "big.png").write_bytes(b"0" * (MarkdownFiles.MAX_BYTES + 1))
    assert _Recorded().files(root).image("big.png") is None


def test_a_markdown_embed_below_the_root_is_read(root: Path) -> None:
    assert _Recorded().files(root).text(str(root / "intro.md")) == "# Intro\n"


def test_a_source_file_embed_is_read(root: Path) -> None:
    assert _Recorded().files(root).text(str(root / "circle.py")) == "# ::md Area\n"


def test_an_embed_of_another_file_type_is_refused(root: Path) -> None:
    assert _Recorded().files(root).text(str(root / "secret.key")) is None


def test_an_embed_outside_the_root_is_refused(root: Path) -> None:
    assert _Recorded().files(root / "sub").text(str(root / "intro.md")) is None


def test_a_path_the_system_rejects_is_recorded_not_raised(root: Path) -> None:
    seen = _Recorded()
    assert seen.files(root).image("a\x00b.png") is None
    assert "cannot be read" in seen.entries[0][1]


# -- downloads --------------------------------------------------------------


@pytest.mark.parametrize(
    "url",
    [
        "file:///etc/passwd",
        "ftp://example.com/a.png",
        "http://127.0.0.1/a.png",
        "http://localhost/a.png",
        "http://[::1]/a.png",
        "http://10.0.0.5/a.png",
        "http://169.254.169.254/latest",
    ],
)
def test_a_download_of_a_non_public_or_non_web_url_fails_without_connecting(
    url: str,
) -> None:
    with pytest.raises(ValueError, match=r"only http|not a public"):
        PinnedFetch(timeout=1.0, total=5.0, limit=10).get(url)


def test_the_connection_goes_to_the_address_that_was_checked(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    resolutions = iter(["93.184.216.34", "127.0.0.1"])  # a rebinding answer
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        _answering(resolutions),
    )
    connected: list[object] = []

    def refuse(address: object, *_a: object) -> socket.socket:
        connected.append(address)
        raise OSError

    monkeypatch.setattr(socket, "create_connection", refuse)
    with pytest.raises(OSError):
        PinnedFetch(timeout=1.0, total=5.0, limit=10).get("http://rebind.example/a.png")
    assert connected == [("93.184.216.34", 80)]


class _Redirect:
    status = 302

    def __init__(self, place: str) -> None:
        self.place = place

    def getheader(self, _name: str) -> str:
        return self.place


class _Connection:
    """A connection that records being closed."""

    def __init__(self) -> None:
        self.sock = None
        self.is_closed = False

    def close(self) -> None:
        self.is_closed = True


def _connecting(_fetch: PinnedFetch, _url: str, _deadline: float) -> _Connection:
    return _Connection()


def test_a_redirect_to_a_private_address_is_refused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    real = PinnedFetch._connect
    calls: list[str] = []

    def connect(self: PinnedFetch, url: str, deadline: float) -> object:
        calls.append(url)
        if len(calls) == 1:
            return _Connection()
        return real(self, url, deadline)

    monkeypatch.setattr(PinnedFetch, "_connect", connect)
    monkeypatch.setattr(PinnedFetch, "_reply", staticmethod(_redirect_to_private))
    with pytest.raises(ValueError, match="not a public address"):
        PinnedFetch(timeout=1.0, total=5.0, limit=10).get("http://a.example/a.png")
    assert calls == ["http://a.example/a.png", "http://10.0.0.5/inside.png"]


def _redirect_to_private(_connection: object, _url: str) -> _Redirect:
    return _Redirect("http://10.0.0.5/inside.png")


def _redirect_again(_connection: object, _url: str) -> _Redirect:
    return _Redirect("http://a/")


def test_more_than_three_redirects_are_refused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(PinnedFetch, "_connect", _connecting)
    monkeypatch.setattr(PinnedFetch, "_reply", staticmethod(_redirect_again))
    with pytest.raises(ValueError, match="too many redirects"):
        PinnedFetch(timeout=1.0, total=5.0, limit=10).get("http://a/")


def test_every_connection_is_closed_even_when_the_reply_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    made: list[_Connection] = []

    def connect(_fetch: PinnedFetch, _url: str, _deadline: float) -> _Connection:
        made.append(_Connection())
        return made[-1]

    monkeypatch.setattr(PinnedFetch, "_connect", connect)
    monkeypatch.setattr(PinnedFetch, "_reply", staticmethod(_redirect_again))
    with pytest.raises(ValueError, match="too many redirects"):
        PinnedFetch(timeout=1.0, total=5.0, limit=10).get("http://a/")
    assert [c.is_closed for c in made] == [True] * 4


def _loopback(_host: str, _port: int) -> str:
    return "127.0.0.1"


class _Drip(http.server.BaseHTTPRequestHandler):
    """Answers at once, then sends the body a byte at a time, slowly."""

    def do_GET(self) -> None:
        self.send_response(200)
        self.send_header("Content-Length", "1000")
        self.end_headers()
        for _ in range(1000):
            self.wfile.write(b"x")
            self.wfile.flush()
            time.sleep(0.1)

    def log_message(self, format: str, *args: object) -> None:
        return None


def test_a_slow_drip_body_ends_at_the_total_deadline(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Drip)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setattr(PinnedFetch, "_public_address", staticmethod(_loopback))
    started = time.monotonic()
    try:
        with pytest.raises((ValueError, TimeoutError)):
            PinnedFetch(timeout=5.0, total=0.6, limit=10_000).get(
                f"http://localhost:{server.server_port}/a.png"
            )
    finally:
        server.shutdown()
        server.server_close()
    assert time.monotonic() - started < 3.0


def _settled(
    downloads: ImageDownloads, url: str
) -> imgui_bundle.rich_md.MarkdownDownloadResult:
    import imgui_bundle

    for _ in range(200):
        result = downloads.download(url)
        if result.status != imgui_bundle.rich_md.MarkdownDownloadStatus.downloading:
            return result
        time.sleep(0.01)
    msg = "download did not settle"
    raise AssertionError(msg)


def test_a_failed_download_is_not_retried_until_the_backoff_passes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import imgui_bundle

    calls: list[str] = []

    def failing(_self: PinnedFetch, url: str) -> bytes:
        calls.append(url)
        msg = "boom"
        raise ValueError(msg)

    monkeypatch.setattr(PinnedFetch, "get", failing)
    downloads = ImageDownloads()
    first = _settled(downloads, "http://a.example/x.png")
    assert first.status == imgui_bundle.rich_md.MarkdownDownloadStatus.failed
    assert first.error_message == "boom"
    downloads.download("http://a.example/x.png")
    assert len(calls) == 1
    later = time.monotonic() + ImageDownloads.BACKOFF_SECONDS + 1
    monkeypatch.setattr(time, "monotonic", lambda: later)
    _settled(downloads, "http://a.example/x.png")
    assert len(calls) == 2


def test_a_delivered_image_is_not_kept(monkeypatch: pytest.MonkeyPatch) -> None:
    import imgui_bundle

    monkeypatch.setattr(PinnedFetch, "get", _giving_bytes)
    downloads = ImageDownloads()
    result = _settled(downloads, "http://a.example/x.png")
    assert result.status == imgui_bundle.rich_md.MarkdownDownloadStatus.ready
    assert "http://a.example/x.png" not in downloads._fetches._table


def test_the_download_table_is_bounded(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(PinnedFetch, "get", _giving_nothing)
    downloads = ImageDownloads()
    for number in range(ImageDownloads.KEPT + 20):
        downloads.download(f"http://a.example/{number}.png")
    assert len(downloads._fetches._table) <= ImageDownloads.KEPT


def test_a_refused_download_says_image_downloads_are_off() -> None:
    result = ImageDownloads().refuse()
    assert "off for this element" in result.error_message
