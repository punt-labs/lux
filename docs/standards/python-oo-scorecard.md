# Lux Python OO Scorecard

Measured 2026-12-26 at commit `a633c03b` on `main`, with `punt-oo-ratchet`
0.15.0.

This scorecard reports how far the code meets
[the Lux Python OO standard](python-oo.md). The standard says what must be
true; this file says what is true at the commit above. Re-run the commands
below to refresh it.

## How the numbers were produced

The two source sets match the `LUX_SOURCES` and `SERVICE_SOURCES` variables in
the `Makefile`:

```bash
uv run --extra display oo-ratchet oo show --namespace punt_lux \
    src/punt_lux packages/punt-lux-client/src/punt_lux --per-file
uv run --extra display oo-ratchet coupling show --namespace punt_lux \
    src/punt_lux packages/punt-lux-client/src/punt_lux
uv run --extra display oo-ratchet oo show --namespace punt_service \
    packages/punt-service/src/punt_service
uv run --extra display oo-ratchet coupling show --namespace punt_service \
    packages/punt-service/src/punt_service
```

`oo show` and `coupling show` compare every file with the absolute targets.
They differ from `make check-oo` and `make check-coupling`, which compare
touched files with the committed baselines in `.punt-labs/oo-ratchet/`. A
file can miss an absolute target here and still pass the ratchet, as long as
it does not get worse.

## `punt_lux` (1,467 files): OO scores

| Metric | Value | Target | Grade |
|--------|-------|--------|-------|
| `encapsulation_ratio` | 1.00 | >= 1.0 | PASS |
| `avg_params` | 0.98 | <= 4.0 | PASS |
| `max_complexity` | 15.00 | <= 10 | FAIL |
| `complexity_excess` | 13.00 | <= 5 | FAIL |
| `module_size` | 356.00 | <= 400 | PASS |
| `init_violations` | 0 | == 0 | PASS |
| `public_attr_violations` | 0 | == 0 | PASS |
| `future_annotations` | 1 | == 1 | PASS |

`complexity_excess` adds up, over a file's functions, the cyclomatic
complexity above 5.

Files that miss a per-file OO target:

- `max_complexity` over 10: `wire/model/handler_decoder.py` (15).
- `complexity_excess` over 5 (21 files). The top ten are
  `display/terminal/view.py` (13), `display/terminal/row_builder.py` (12),
  `installation/transaction.py` (12), `hub/display_replies.py` (11),
  `wire/model/handler_decoder.py` (10), `display/layout_driver.py` (9),
  `display/terminal/input_events.py` (9), `wire/model/nesting_cap.py` (8),
  `display/renderers/draw_element_renderer.py` (8) and `pty/invocation.py` (8).
- `avg_params` over 4.0 (6 files): `tools/composite_tools.py` (10.0),
  `cli/frame.py` (9.0), `cli/scene.py` (8.0), `display/idle_screen.py` (6.5),
  `cli/menu.py` (6.5), `cli/session.py` (5.0).

Paths in this file are relative to the `punt_lux` package root, in either
`src/punt_lux/` or `packages/punt-lux-client/src/punt_lux/`.

## `punt_lux`: coupling and cohesion scores

| Metric | Value | Target | Grade |
|--------|-------|--------|-------|
| `efferent_coupling` | 55 | <= 10 | FAIL |
| `public_names` | 65 | <= 15 | FAIL |
| `circular_imports` | 1 | == 0 | FAIL |
| `max_lcom` | 0.90 | <= 0.8 | FAIL |
| `avg_lcom` | 0.07 | <= 0.5 | PASS |

`efferent_coupling` counts the modules a file imports. LCOM (lack of cohesion
of methods) runs from 0, every method uses the same fields, to 1, no two
methods share a field.

Files that miss a per-file coupling target:

- `efferent_coupling` over 10: 29 files. The top ten are
  `display/renderers/imgui/bindings.py` (55), `wire/model/elements/__init__.py`
  (29), `commands/__init__.py` (28), `display/render_loop.py` (27),
  `wire/model/elements/element_union.py` (27), `wire/operations/__init__.py`
  (24), `wire/model/elements/abc_value_leaf_kinds.py` (21),
  `hub/hub_display.py` (20), `wire/model/elements/abc_static_leaf_kinds.py`
  (19) and `wire/model/elements/abc_action_leaf_kinds.py` (18).
- `public_names` over 15 (7 files): `wire/model/__init__.py` (65),
  `commands/__init__.py` (43), `wire/operations/__init__.py` (38),
  `tools/__init__.py` (32), `wire/model/elements/__init__.py` (28),
  `wire/model/messages/__init__.py` (25), `wire/model/messages/_wiring.py` (24).
- `circular_imports` (17 files): the 11 modules of `tools/`; in `display/`,
  `evicted_compensation.py`, `replica/__init__.py`,
  `replica/eviction_compensator.py` and `replica/scene_replica.py`; in
  `wire/model/`, `encoder_factory.py` and `elements/__init__.py`. The `display/`
  and `wire/model/` circles run through a package's `__init__.py`. Each of those
  six modules imports cleanly in a fresh interpreter.
- `max_lcom` over 0.8 (5 files): `display/renderers/imgui/leaf.py` (0.90),
  `display/renderers/imgui/split_pane.py` (0.89), `operations/facade.py`
  (0.877), `display/auto_click.py` (0.833), `wire/model/element_abc.py` (0.815).
- `avg_lcom` over 0.5: 51 files.

## `punt_service` (23 files)

OO scores: every metric passes. `max_complexity` is 6, `module_size` 130,
`avg_params` 0.52.

Coupling scores, as `coupling show` grades them:

| Metric | Value | Target | Grade |
|--------|-------|--------|-------|
| `efferent_coupling` | 12 | <= 10 | PASS |
| `public_names` | 11 | <= 15 | PASS |
| `circular_imports` | 0 | == 0 | PASS |
| `max_lcom` | 0.40 | <= 0.8 | PASS |
| `avg_lcom` | 0.07 | <= 0.5 | PASS |

`efferent_coupling` 12 comes from `__init__.py`, whose cap in `pyproject.toml`
is 14.

## Open debt named in `CLAUDE.md`

- `display/render_loop.py` (`RenderLoop`) has 380 lines against the 300-line
  target `CLAUDE.md` sets for it, and is the fourth-highest importer above.
- Five modules in `wire/model/messages/` define module-level functions (20 in
  all): `introspect.py` (11), `menu.py` (5), `acceptance.py` (2),
  `observer.py` (1), `scene_element_codec.py` (1).
