# Lux Introspection API

**Status:** design target for the verification and control tools.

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

The read-only introspection tools are:

- `scene_inspect`
- `scene_ls`
- `frame_ls`
- `frame_inspect`
- `event_ls`
- `error_ls`
- `session_ls`
- `menu_ls`
- `display_info` (`part`: `meta`, `window`, `theme`, `state`, `link`, `mode`)
- `display_screenshot`

Together these let an agent confirm things like:

- a dialog rendered
- a click was registered
- a scene changed after a handler ran
- the display encountered or did not encounter an error

### Room frame reads

`frame_ls` and `frame_inspect` use the Hub's local placement records. A read
ID names one showing, independent of its title, owner key and Room number.
The Hub checks the reader's uninterrupted visit and the target's placement
and lifetime before releasing the result. Expensive dataset expansion happens
outside the store lock. A move away and back invalidates a pending read.

The Hub records publisher attribution at creation. Every scene in a frame
carries the same attribution. For passive reports, the Hub verifies the
publishing process from the accepted socket outside the store lock. It saves
`FrameProvenance` in the same SQLite transaction as the first body and grant.
Restoration uses `Scope.on_behalf_of` and the stored source. The report body
and caller-declared identity headers cannot supply that source. Revocation
removes it with the body and credentials. See [Read a Room](../../reference.md#read-a-room).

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
step in its own right: the agent gets a precise, machine-readable account of
what was wrong with its own tree and can correct it in one round, rather than
rendering garbage and inspecting the damage afterward.

The two mechanisms compose: validation catches malformed input before render;
read-only introspection (`scene_inspect`, `event_ls`, `error_ls`)
confirms what the valid tree became once rendered.

## Control

Some operations change live display or Hub state. Those are control
operations, not introspection.

The architectural split is:

- **introspection:** observe without modifying
- **control:** modify live state intentionally

Control operations should be documented and gated separately from read-only
inspection.

### Repo-scoped display config

The display-mode operation is scoped to a caller-supplied repository, not to
server-global state. The MCP tool `display_info` with `part="mode"` requires an absolute
`repo` path naming the caller's project. It reads the display preference from
`.punt-labs/local/lux/display.local.md` in the repository's main checkout,
falling back to `.punt-labs/lux.md` when the local file is absent.
luxd holds no display-config state of its own — it runs wherever the service
manager started it (typically `$HOME`), so every caller must say which project
it means. A missing, relative, or non-existent
`repo` argument is rejected with an `invalid_request` error. Changing the
preference is a CLI action (`lux display mode on|off --repo <path>`), not an
MCP tool.

## Scope

Introspection is about live Lux state, not about guessing from logs or asking a
human to describe what happened.

The API should expose enough information to inspect:

- current UI structure
- current clients and registrations
- recent interactions
- recent errors
- current display metadata

Those inspection tools exist to verify what the real Hub/Display system did,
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
ImGui state. The design requirement is the stable set of inspection tools;
the routing behind them may change.
