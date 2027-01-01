"""Per-family ops-surface Protocols and the ``Ctx`` that carries them."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol, runtime_checkable

from punt_lux.wire.ops.frame import FrameOps as FrameOps
from punt_lux.wire.ops.topic import TopicOps as TopicOps

if TYPE_CHECKING:
    from punt_lux.wire.model.client_identity import ClientIdentity
    from punt_lux.wire.model.session_callback import CallbackInvocation
    from punt_lux.wire.operations import (
        Cleared,
        ClientList,
        DisplayInfo,
        DisplayModeState,
        InspectScope,
        MenuList,
        Ok,
        OpError,
        Pong,
        RenderRequest,
        RenderTableRequest,
        SceneInspection,
        SceneList,
        SceneShown,
        Scope,
        ThemeState,
        UpdateRequest,
        WindowSettings,
    )
    from punt_lux.wire.operations.callbacks import (
        RegisterCallbackRequest,
        UnregisterCallbackRequest,
    )
    from punt_lux.wire.operations.display_probe import Screenshot
    from punt_lux.wire.operations.identity import Identified
    from punt_lux.wire.operations.menu_results import SetMenuRequest
    from punt_lux.wire.operations.query_errors import RecentErrors
    from punt_lux.wire.operations.query_events import RecentEvents
    from punt_lux.wire.operations.room_status import RoomStatus
    from punt_lux.wire.operations.service_requests import RegisterServiceRequest
    from punt_lux.wire.operations.service_results import ServiceList


@runtime_checkable
class PingOps(Protocol):
    """The ops surface :mod:`punt_lux.commands.ping` reads."""

    def ping(self, wait: float | None = None) -> Pong | OpError:
        """Round-trip a display ping bounded by ``wait`` seconds."""
        ...


@runtime_checkable
class SceneOps(Protocol):
    """The ops surface the scene commands read."""

    def render(
        self, request: RenderRequest | OpError, *, scope: Scope
    ) -> SceneShown | OpError:
        """Install a whole scene."""
        ...

    def update(
        self, scene_id: str, request: UpdateRequest | OpError, *, scope: Scope
    ) -> SceneShown | OpError:
        """Apply a patch batch to a scene."""
        ...

    def clear_scene(self, *, scope: Scope, scene_id: str) -> Cleared | OpError:
        """Clear just ``scene_id``."""
        ...

    def clear(self, *, scope: Scope) -> Cleared | OpError:
        """Clear every scene the caller owns."""
        ...

    def render_table(
        self, request: RenderTableRequest | OpError, *, scope: Scope
    ) -> SceneShown | OpError:
        """Render a filterable table scene."""
        ...

    def inspect_scene(
        self, scene_id: str, *, scope: Scope, facts: InspectScope
    ) -> SceneInspection | OpError:
        """Return the caller's own scene tree."""
        ...

    def list_scenes(self) -> SceneList | OpError:
        """List every live scene and frame from the authoritative store."""
        ...


@runtime_checkable
class MenuOps(Protocol):
    """The ops surface the menu commands read."""

    def set_menu(
        self, request: SetMenuRequest | OpError, *, scope: Scope
    ) -> Ok | OpError:
        """Replace the caller's Hub-owned menu bar; the replicator pushes it."""
        ...

    def list_menus(self) -> MenuList | OpError:
        """Return the Hub-authoritative menu bar."""
        ...


@runtime_checkable
class SessionOps(Protocol):
    """The ops surface the session commands read."""

    def room_status(self, *, scope: Scope) -> RoomStatus | OpError:
        """Read local Room membership for the calling session."""
        ...

    def list_clients(self) -> ClientList | OpError:
        """List the Hub's sessions and their scopes."""
        ...

    def identify(
        self, declaration: dict[str, object], *, scope: Scope
    ) -> Identified | OpError:
        """Record the caller's declared identity, or reject a malformed one."""
        ...


@runtime_checkable
class CallbackRegisterOps(Protocol):
    """The writes to a session's menu callbacks: registering and withdrawing one.

    One lifecycle over one store, and both have a REST route. The pending read
    (below) has none: its delivery is the listen leg's ``take`` drain, which a
    stateless REST request cannot bind to.
    """

    def register_callback(
        self, request: RegisterCallbackRequest | OpError, *, scope: Scope
    ) -> Ok | OpError:
        """Register a menu callback for the caller's session."""
        ...

    def unregister_callback(
        self, request: UnregisterCallbackRequest | OpError, *, scope: Scope
    ) -> Ok | OpError:
        """Withdraw one of the caller's menu callbacks."""
        ...


@runtime_checkable
class CallbackPendingOps(Protocol):
    """The ops surface :mod:`punt_lux.commands.callback_pending` reads.

    No REST route exists or can exist for this read (ratified:
    ``tests/rest/test_app.py`` ``_MCP_ONLY``) -- delivery is the listen
    leg's drain, which only the in-process ``Operations`` facade can serve.
    """

    def pending_callbacks(self, *, scope: Scope) -> tuple[CallbackInvocation, ...]:
        """Return the caller's held callback invocations without clearing them."""
        ...


@runtime_checkable
class ServiceOps(Protocol):
    """The ops surface the ``service`` commands read.

    ``relay`` is not here: it is the one call every service's own commands make,
    and there is deliberately no generic "call any service" command (DES-107).
    """

    def register_service(
        self, request: RegisterServiceRequest | OpError, *, scope: Scope
    ) -> Ok | OpError:
        """Register the service the caller serves."""
        ...

    def list_services(self, *, scope: Scope) -> ServiceList | OpError:
        """List which hosts serve which services."""
        ...


@runtime_checkable
class EventOps(Protocol):
    """The ops surface :mod:`punt_lux.commands.event_ls` reads."""

    def list_recent_events(self, count: int) -> RecentEvents | OpError:
        """Return the display's recent interactions."""
        ...


@runtime_checkable
class ErrorOps(Protocol):
    """The ops surface :mod:`punt_lux.commands.error_ls` reads."""

    def list_errors(self, count: int) -> RecentErrors | OpError:
        """Return the display's recent errors."""
        ...


@runtime_checkable
class DisplayInfoOps(Protocol):
    """The ops surface :mod:`punt_lux.commands.display_info` reads."""

    def get_display_info(self) -> DisplayInfo | OpError:
        """Return the display's backend, geometry, frame rate, and identity."""
        ...


@runtime_checkable
class ThemeOps(Protocol):
    """The ops surface the display-theme commands read."""

    def get_theme(self) -> ThemeState | OpError:
        """Return the active theme and the themes available to switch to."""
        ...


@runtime_checkable
class WindowOps(Protocol):
    """The ops surface the display-window commands read."""

    def get_window_settings(self) -> WindowSettings | OpError:
        """Return the window's opacity, font scale, decoration, and idle rate."""
        ...


@runtime_checkable
class DisplayModeOps(Protocol):
    """The ops surface the display-mode config commands read."""

    def read_display_mode(self, repo: str) -> DisplayModeState | OpError:
        """Read a project's display mode."""
        ...


@runtime_checkable
class ScreenshotOps(Protocol):
    """The ops surface :mod:`punt_lux.commands.display_screenshot` reads."""

    def screenshot(self) -> Screenshot | OpError:
        """Capture the display framebuffer and return the image path."""
        ...


@dataclass(frozen=True, slots=True)
class Ctx[OpsT]:
    """Collaborators shared by every command.

    Attributes:
        ops: The ops family surface this command reads -- narrowed per command
            (``Ctx[SceneOps]``, ``Ctx[PingOps]``, ...) so a stub test and a
            remote transport each need only satisfy the family they touch.
            ``Ctx`` is invariant in ``OpsT`` (PEP 695 gives no variance
            keyword), so build it either inline as a call argument or with an
            explicit ``Ctx[SomeOps]`` annotation on the assignment.
        identity: The caller's declared identity (DES-086). Store lookups key
            by ``identity.name`` / ``identity.repo`` / ``identity.agent``.
    """

    ops: OpsT
    identity: ClientIdentity
