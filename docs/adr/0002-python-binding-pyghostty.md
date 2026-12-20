# ADR-0002: Bind libghostty-vt with pyghostty, pinned exactly, behind one module

- **Status:** SHIPPED (`pyproject.toml` pins `pyghostty==0.1.4`)
- **Date:** 2026-11-15
- **Evidence:** `src/punt_lux/terminal/ffi.py`

## Context

The Lux display is Python. There are several Python bindings for libghostty-vt:

- **pyghostty** (AnswerDotAI): cffi, prebuilt wheels for macOS and Linux, the
  most used.
- **evp:** PyO3 over the Rust crate, with the nicest Python API.
- **python-libghostty-vt:** cffi, fully typed.

pyghostty's friendly layer (`Terminal`) covers text, cursor, style and resize.
The renderer needs much more: render state, raw packed cells, key and mouse
encoders, selection and paste. Those are only in pyghostty's generated
low-level layer (`ffi`/`lib`), plus two private helpers.

## Decision

- Use **pyghostty 0.1.4**, **pinned exactly** in the `display` and `terminal` extras, because
  the code uses its low-level and private API.
- Keep **every** runtime import of pyghostty in one module,
  `src/punt_lux/terminal/ffi.py`:
  - the raw terminal handle
  - the scroll call that passes a union by value
  - string reads
  - re-exports of `ffi`, `lib` and `init_sized`

  The rest of the package imports from `ffi.py`.
- Read the packed-cell bit layout from the loaded library's
  `ghostty_type_json()` manifest at run time, never hard-coded (ADR-0003).

## Consequences

- A pyghostty or Ghostty upgrade is checked in two places: `ffi.py`, plus
  `display/terminal/cell_layout.py` for the manifest.
- Type checking:
  - pyghostty ships no type stubs, so Lux keeps its own in
    `typings/pyghostty/`. mypy and pyright both read them, and the terminal
    modules carry no file-level pyright directives.
- Platforms: pyghostty has wheels for macOS (arm64, x86_64) and Linux (x86_64,
  aarch64), matching Lux's platforms (DES-001). There is no Windows wheel.
- If pyghostty stalls, the C ABI is stable, so a fork or another binding only
  touches `ffi.py`.

## Alternatives considered

- **evp:** better API, but very new, and it doesn't expose the raw cell view
  the bulk decoder relies on.
- **A C or Cython extension:** fastest, but adds a build step to an otherwise
  pure-Python install. Not needed after ADR-0003.
- **Our own cffi binding:** pyghostty already does exactly this, generated from
  the headers.
