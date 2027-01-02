# Working with the ratchets

**Ratchet tooling:** `uv sync` installs the dev-only PyPI package
`punt-oo-ratchet==0.19.0`. The `oo-ratchet oo`, `oo-ratchet coupling`, and
`oo-ratchet suppressions` commands power the Makefile gates; do not embed
copies under `tools/`. Their baselines and audit logs are committed under `.punt-labs/oo-ratchet/`.

**OO ratchet:** `make check-oo` (part of `make check`) compares current OO scores against `.punt-labs/oo-ratchet/oo-baseline.json`. It passes only if no metric regressed on touched files and at least one metric improved, unless every touched file already meets every target. It fails if any metric got worse, or if nothing improved while a touched file still misses a target.

**Why the ratchet exists — and how to work with it, not against it.** The ratchet is a tech-debt paydown mechanism: like paying down a loan, you retire OO debt a bit at a time, on every change, *including in parts of the code unrelated to the feature you came to write*. This is deliberate, and it is counterintuitive because it means **taking on additional scope on purpose**. When you touch a module, the expectation is a real, medium-scale OO improvement to it — extract a class, move behavior onto the data, replace a `str`-with-comment with a `Literal`, kill an Optional — not the smallest possible edit that clears the "at least one metric improved" bar. **Squeezing one trivial change in under the limit and moving on is a failure of the mechanism, even when the check goes green.** A lot of time gets wasted fighting the ratchet over tiny deltas and near-misses; that time should instead go straight into a substantive improvement to the module you are already sitting in. Bigger, deliberate improvements clear the ratchet trivially and pay the debt down far faster than a stream of minimal ones. When in doubt: improve more, not less. Make the medium-scale improvement at every opportunity.

**PRs do not need to be "pure," and purity is never a reason to hold back an improvement.** These PRs are agent-reviewed and squash-merged — the whole branch collapses to one commit on `main`, so the "normal fencing" (one-concern-per-PR, keep-the-diff-minimal, split-out-the-unrelated-bit) does not apply. Do not spend time policing scope: a docs tweak, an OO/complexity paydown, or an adjacent bug fix riding along with a feature PR is welcome, not a violation. **The operator explicitly rejects rules that make it harder to improve code.** If you are in a file and can make it better, do it — never revert or defer a genuine improvement to keep a PR "clean," and never open a separate PR solely for purity. The one real constraint is mechanical, not stylistic: when multiple agents share one worktree, don't let them edit the same uncommitted lines simultaneously — sequence them so no one's work is clobbered. That is about not losing work, not about scope.

Workflow:

1. Write code that improves OO quality on the files you touch.
2. `make check` runs the OO ratchet (`make check-oo`). If it fails, fix the regression.
3. After all checks pass, run `make update-oo` to write the new baseline.
4. Stage `.punt-labs/oo-ratchet/oo-baseline.json` and `.punt-labs/oo-ratchet/oo-audit.jsonl` with your commit — they are committed files.

**Do not negotiate with the ratchet.** Do not edit `.punt-labs/oo-ratchet/oo-baseline.json` by hand. Do not suppress `check-oo`. Do not argue a regression is "acceptable." If the ratchet fails, improve the code until it passes. The ratchet is the quality standard's enforcement — working around it defeats the purpose.

- `make check-oo` — OO ratchet against baseline.
- `make update-oo` — update baseline and append to audit log after improvements.
- `make report` — full diagnostics including per-file OO breakdown.
- `make metrics` — ABC complexity analysis.
- `make coverage` — test coverage HTML report.

**Makefile note:** the ratchet, lint, type and test targets run through `uv run --extra display`; `check-comments` and `check-docstrings` use `uv run --locked`. pyright runs via `npx pyright` (not `uv run pyright`) because the display extras pull native dependencies that confuse uv's pyright wrapper.
