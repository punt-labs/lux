# Friendly Names in Frame Names

Draft text to move into `DESIGN.md` and `CHANGELOG.md`.

## DESIGN.md

## DES-137: A Frame Name Uses the Friendly Name Its Owner Declares

**Status.** ACCEPTED by operator ruling of 2026-12-24. Amends DES-133 decision 6.
Builds on DES-089, DES-100, DES-116, DES-134 and DES-136.

**Problem.** A terminal was named `pembroke.user.home.lab :: luxd-pty ::
Terminal 1`. The daemon declares the friendly name Terminals and Services lists
it under that name, but DES-133 decision 6 kept the program name in frame names.
One daemon had two names.

**Decision.**

1. A program name does not appear as the owner of a frame when the daemon
   declares a friendly name. The frame above is `pembroke.user.home.lab ::
   Terminals :: Terminal 1`. This replaces the sentence of DES-133 decision 6
   that titles a frame by the roster name, not the friendly name.
2. `ClientIdentity.listed_as` stays the one answer to "friendly name, else
   fallback". `ClientIdentity.menu_label`, which the roster numbers, asks it for
   a client with no repository. The tile border, floating title bar, Frames
   menu, dock bar and info panel read that one roster name.
3. A client with a repository is named by its project, as before.
4. Two owners that declare one friendly name are numbered: `Terminals`,
   `Terminals (2)` (DES-064, DES-116).
5. A connection that declares again with a new friendly name takes it, and its
   scenes are sent again. The roster renames a shared name only when the
   connection that first took it declares the change.
6. Only the shown text changes. Connection ids, hidden ImGui ids, menu group
   keys and the declared identity are unchanged. `session_ls` and the info
   panel's "Declared name" row report the declared name, `luxd-pty`, because
   they report what the client declared, not what a frame is called.

## CHANGELOG.md

Under `## [Unreleased]`, `### Fixed`:

- Frame names use the friendly name a daemon declares: a terminal is named
  `Terminals`, not `luxd-pty`.
