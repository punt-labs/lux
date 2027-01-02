"""Repository integration shared by the CLI and the MCP server."""

from __future__ import annotations

import logging
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Literal

from punt_lux.kernel.checkout import (
    PERSONAL,
    SHARED,
    ActivationState,
    Checkout,
    Scope,
)
from punt_lux.kernel.enabled_checkouts import EnabledCheckouts
from punt_lux.service.activation_file import ActivationFile
from punt_lux.service.claude_import import ClaudeImport
from punt_lux.service.display_preference import DisplayPreference
from punt_lux.service.enablement_files import EnablementFiles, VendoredGuide

logger = logging.getLogger(__name__)

type Action = Literal["enable", "disable"]
type Integration = Literal["claude", "opencode"]


@dataclass(frozen=True, slots=True)
class _ActivationMarkers:
    """Own the checkout policy shared by both hosts."""

    checkout: Checkout
    scope: Scope

    @property
    def directory(self) -> Path:
        """Return the selected marker directory."""
        return self.checkout.root / (SHARED if self.scope == "project" else PERSONAL)

    @property
    def enabled(self) -> Path:
        """Return the marker that opts this scope in."""
        return self.directory / "enabled"

    @property
    def muted(self) -> Path:
        """Return the local override for a shared checkout."""
        return self.checkout.root / PERSONAL / "disabled"

    @property
    def _opt_out(self) -> Path:
        return self.checkout.root / SHARED / "opt-out"

    @property
    def inherited(self) -> bool:
        """Report whether local activation inherits the project's policy."""
        shared = self.checkout.root / SHARED / "enabled"
        return self.scope == "local" and shared.exists()

    def validate(self, *, changes_policy: bool) -> None:
        """Reject changes outside this checkout and scope."""
        if changes_policy and self.scope != "project":
            msg = "Opt-out changes require --scope project"
            raise ValueError(msg)
        if self.checkout.root == Path.home().resolve():
            msg = "The home directory contains user-global Claude settings"
            raise ValueError(msg)
        for path in (self.enabled, self.muted, self._opt_out):
            if path.resolve() != path:
                msg = f"Lux activation marker must not follow symlinks: {path}"
                raise ValueError(msg)

    def require_consent(self, *, clear_opt_out: bool) -> None:
        """Refuse implicit removal of an explicit opt-out."""
        if self._opt_out.exists() and not clear_opt_out:
            msg = (
                f"Lux opted out by {self._opt_out}; use --scope project --clear-opt-out"
            )
            raise ValueError(msg)

    def unmute(self) -> None:
        """Remove only a private local override."""
        if self.muted.exists(follow_symlinks=False):
            self.checkout.require_private(self.muted)
            self.muted.unlink(missing_ok=True)

    def enable(self, batch: EnablementFiles.WriteBatch, *, clear_opt_out: bool) -> None:
        """Opt in, preserving any shared policy on local enable."""
        if not self.inherited:
            batch.mark(self.enabled)
        if self.scope == "local":
            self.unmute()
        if clear_opt_out:
            self._opt_out.unlink(missing_ok=True)

    def mark_by_hand(self, batch: EnablementFiles.WriteBatch) -> None:
        """Record that a linked worktree inheriting the policy was turned on here.

        Its committed marker came with it, so only a private marker says the
        user chose this worktree. An unignored marker path is reported, not
        written, and leaves the inherited integration on.
        """
        if not (self.inherited and self.checkout.is_linked_worktree):
            return
        try:
            self.checkout.require_private(self.enabled)
        except ValueError as error:
            batch.note(f"This worktree is not on the checkout list: {error}")
            return
        batch.mark(self.enabled)

    def disable(self, batch: EnablementFiles.WriteBatch, *, opt_out: bool) -> None:
        """Mute inherited activation or withdraw this scope's marker."""
        if self.inherited:
            batch.mark(self.muted)
        if opt_out:
            batch.mark(self._opt_out)
        self.enabled.unlink(missing_ok=True)


@dataclass(frozen=True, slots=True)
class Enablement:
    checkout: Checkout
    scope: Scope
    integration: Integration = "claude"

    @property
    def _markers(self) -> _ActivationMarkers:
        return _ActivationMarkers(self.checkout, self.scope)

    @property
    def directory(self) -> Path:
        return self._markers.directory

    @property
    def imports(self) -> ClaudeImport:
        root = self.checkout.root
        host = "CLAUDE.md" if self.scope == "project" else "CLAUDE.local.md"
        guide = (self.directory / "CLAUDE.md").relative_to(root).as_posix()
        return ClaudeImport(ActivationFile(root / host), f"@{guide}".encode())

    def apply(
        self,
        action: Action,
        *,
        refresh: bool = False,
        opt_out: bool = False,
        clear_opt_out: bool = False,
    ) -> ActivationState:
        """Change the markers, then make the checkout list agree with them."""
        state = self._change(
            action, refresh=refresh, opt_out=opt_out, clear_opt_out=clear_opt_out
        )
        return state.with_note(EnabledCheckouts.sync(self.checkout))

    def _change(
        self, action: Action, *, refresh: bool, opt_out: bool, clear_opt_out: bool
    ) -> ActivationState:
        self._markers.validate(changes_policy=opt_out or clear_opt_out)
        if action == "enable":
            self._markers.require_consent(clear_opt_out=clear_opt_out)
        if self.integration == "opencode":
            return self._markers_only(
                action, opt_out=opt_out, clear_opt_out=clear_opt_out
            )
        if action == "enable":
            notice = self._enable(refresh=refresh, clear_opt_out=clear_opt_out)
            return replace(self.checkout.state(), notice=notice)
        notice = self._disable(opt_out=opt_out)
        return replace(self.checkout.state(), notice=notice)

    def _markers_only(
        self, action: Action, *, opt_out: bool, clear_opt_out: bool
    ) -> ActivationState:
        markers = self._markers
        if self.scope == "local":
            self.checkout.require_private(markers.enabled, markers.muted)
        with EnablementFiles.WriteBatch.writes() as batch:
            if action == "enable":
                markers.enable(batch, clear_opt_out=clear_opt_out)
                markers.mark_by_hand(batch)
            else:
                markers.disable(batch, opt_out=opt_out)
        if action == "enable":
            self._migrate_display()
        return self.checkout.state().with_note(batch.notice or "")

    def _enable(self, *, refresh: bool, clear_opt_out: bool) -> str | None:
        if self._markers.inherited:
            return self._enable_inherited(refresh=refresh)
        guide = self._guide
        self._check_personal_paths(guide)
        content = guide.prepare(refresh=refresh)
        with self._files.integration(add=True) as batch:
            guide.deposit(content, batch=batch)
            self._markers.enable(batch, clear_opt_out=clear_opt_out)
        self._migrate_display()
        return batch.notice

    def _enable_inherited(self, *, refresh: bool) -> str | None:
        with self._files.retirement(self._settings_paths) as batch:
            if refresh:
                self._refresh_local_guide(batch)
            self._markers.unmute()
            self._markers.mark_by_hand(batch)
        return batch.notice

    def _refresh_local_guide(self, batch: EnablementFiles.WriteBatch) -> None:
        guide = self._guide
        if not self.imports.references(guide.guide):
            batch.note("No active local Lux guide to refresh; guide files unchanged.")
            return
        self.checkout.require_private(*guide.paths, self._markers.muted)
        guide.deposit(guide.prepare(refresh=True), batch=batch)

    def _disable(self, *, opt_out: bool) -> str | None:
        self._check_personal_paths()
        with self._files.integration(add=False) as batch:
            self._markers.disable(batch, opt_out=opt_out)
        return batch.notice

    def _migrate_display(self) -> None:
        try:
            DisplayPreference(self.checkout.root).migrate()
        except (OSError, ValueError) as exc:
            logger.warning("Could not migrate the legacy display preference: %s", exc)

    def _check_personal_paths(self, guide: VendoredGuide | None = None) -> None:
        if self.scope == "project":
            return
        host = self.imports.host
        hosts = (host.path, host.lock_path, *self._settings_paths)
        markers = (self._markers.enabled, self._markers.muted)
        guide_paths = () if guide is None else guide.paths
        self.checkout.require_private(*hosts, *markers, *guide_paths)

    @property
    def _settings_paths(self) -> tuple[Path, Path]:
        settings = ActivationFile(self.checkout.root / ".claude/settings.local.json")
        return settings.path, settings.lock_path

    @property
    def _files(self) -> EnablementFiles:
        return EnablementFiles(self.imports, self.checkout.root, self.scope)

    @property
    def _guide(self) -> VendoredGuide:
        return VendoredGuide(self.directory)
