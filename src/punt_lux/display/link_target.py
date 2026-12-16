"""LinkTarget -- what a clicked markdown href may do: browser or agent."""

from __future__ import annotations

import re
from typing import Final, Self, final
from urllib.parse import SplitResult, urlsplit

__all__ = ["LinkTarget"]

# Schemes the Display hands to the desktop. A ``mailto:`` URL can carry attach=
# and bcc= fields, so it is not one of them.
_BROWSER_SCHEMES: Final = frozenset({"http", "https"})
_MAX_URL_CHARS: Final = 2048
_MAX_HREF_BYTES: Final = 2048
# Space, C0 and C1 controls, DEL, and the line and paragraph separators: a NUL
# reaches Popen, a newline splits a header, and none belongs in a URL.
_CONTROL: Final = re.compile(r"[\x00-\x20\x7f-\x9f\u2028\u2029]")
# Fixed text: the href can carry a token, so no refusal quotes it.
_NOT_BROWSER: Final = "href is not a safe browser link"


@final
class LinkTarget:
    """A clicked href, untrusted text written by the document's author."""

    _href: str
    __slots__ = ("_href",)

    def __new__(cls, href: str) -> Self:
        self = super().__new__(cls)
        self._href = href
        return self

    @property
    def href(self) -> str:
        """Return the href exactly as written."""
        return self._href

    def is_deliverable(self) -> bool:
        """Return whether the href is small enough to send to the agent."""
        return len(self._href.encode(errors="replace")) <= _MAX_HREF_BYTES

    def browser_url(self) -> str:
        """Return the normalized URL for the desktop browser.

        Raises:
            ValueError: the href is not a plain http or https link, carries a
                space or control character, is over 2048 characters, has no
                host, or cannot be parsed. The message never contains the href.
        """
        if len(self._href) > _MAX_URL_CHARS or _CONTROL.search(self._href):
            raise ValueError(_NOT_BROWSER)
        parts = self._split()
        if parts.scheme.lower() not in _BROWSER_SCHEMES or not parts.hostname:
            raise ValueError(_NOT_BROWSER)
        return parts.geturl()

    def _split(self) -> SplitResult:
        """Parse the href, hiding ``urlsplit``'s own message."""
        try:
            return urlsplit(self._href)
        except ValueError:
            raise ValueError(_NOT_BROWSER) from None
