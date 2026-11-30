# Lux Introspection API

**Status:** verification and control surface.

Start with [target.md](./target.md). This document explains how agents and
operators inspect the live system and verify outcomes.

## Purpose

Introspection exists so Lux can be observed through the real running system.

An agent should be able to:

1. drive the system through its real entry point
2. inspect the live result
3. compare the observed result with expected behavior

This is what makes "done" verifiable.

## Read-Only Introspection

The core read-only surface includes:

- `scene_inspect`
- `scene_ls`
- `list_frames`
- `event_ls`
- `error_ls`
- `session_ls`
- `menu_ls`
- `display_info`
- `display_state_get`
- `display_window_get`
- `display_theme_get`
- `display_link_get`
- `display_screenshot`

Together these let an agent confirm things like:

- a dialog rendered
- a click was registered
- a scene changed after a handler ran
- the display encountered or did not encounter an error

### `scene_inspect` render fidelity

Beyond scene structure, `scene_inspect` reports per element:

- `resolved_props` — the element's full resolved state including defaults, so
  an agent can read back both what it sent and what Lux filled in.

## Pre-Render Validation

Introspection verifies what the running system *did*. Self-validation lets an
agent verify what it is *about to* render, before anything is drawn.

When an agent submits a UI, every element self-validates (see
[element-contract.md](./element-contract.md) and [DES-039](../../../DESIGN.md)).
If any element's data does not fit its widget, the render call returns the
collected errors instead of an ack — each naming the offending element's `id`
and `kind` — and the invalid tree is not rendered. This is a verification
surface in its own right: the agent gets a precise, machine-readable account of
what was wrong with its own tree and can correct it in one round, rather than
rendering garbage and inspecting the damage afterward.

The two surfaces compose: validation catches malformed input before render;
read-only introspection (`scene_inspect`, `event_ls`, `error_ls`)
confirms what the valid tree became once rendered.

## Control

Some operations may change live display or Hub state. Those belong to the
control surface, not pure introspection.

The architectural split is:

- **introspection:** observe without modifying
- **control:** modify live state intentionally

Control operations should be documented and gated separately from read-only
inspection.

### Repo-scoped display config

The display-mode operation is scoped to a caller-supplied repository, not to
server-global state. The MCP tool `display_mode_get` requires an absolute
`repo` path naming the caller's project. It reads the display preference from
`.punt-labs/local/lux/display.local.md` in the repository's main checkout,
falling back to the legacy `.punt-labs/lux.md` when the local file is absent.
luxd holds no display-config state of its own — it runs wherever the service
manager started it (typically `$HOME`), so every caller must say which project
it means. A missing, relative, or non-existent
`repo` argument is rejected with an `invalid_request` error. Changing the
preference is a CLI and slash-command action (`lux display mode on|off --repo
<path>`, `/lux y|n`), not an MCP tool.

## Scope

Introspection is about live Lux state, not about guessing from logs or asking a
human to describe what happened.

The API should expose enough information to inspect:

- current UI structure
- current clients and registrations
- recent interactions
- recent errors
- current display metadata

That inspection surface exists to verify what the real Hub/Display system did,
not to infer outcomes from implementation details. Business events, UI updates,
and rendered state should be verifiable without asking the user to narrate what
they saw.

## Relationship To The Architecture

Introspection does not change the authoritative model:

- the Hub remains the authority
- the Display remains the renderer/replica
- introspection simply makes that live system observable

## Implementation Note

The tool and REST query path resolves against `HubDisplay` through
`QueryOperations` (`operations/queries.py`). Scenes, clients, and menus are
answered Hub-authoritatively there — the Hub owns that state and reads it back
directly. Display facts — recent events, errors, display info, theme, window
settings, screenshot, and ping — are proxied over luxd's single bounded
connection to the display, where a display-side `QueryRouter`
(`display/query_dispatcher.py`) serves the render-side handlers that touch
ImGui state. That routing is implementation detail. The architectural point
that outlives it: Lux exposes a stable inspection surface for verification.
