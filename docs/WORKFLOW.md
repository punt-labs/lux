# Development Workflow

All work in this repository runs as three nested loops: the backlog loop
(what is worth doing, in what order), the PR loop (one shippable, revertible
change) and the mission loop (one delegated piece of work inside that change).

The org standards define the loops, their state, and their entry and exit
conditions. This file states the rules lux adds or changes. Where this file
states a rule, it applies in lux; where it is silent, the standard applies.
These are the operator's exceptions to the standards. They hold in lux even
where `workflow.md` §2 says a repo must not weaken a condition:

- at most three review rounds per PR, local and remote together;
- a finding no normal user would hit is dismissed in one line, whatever its
  severity, and the leader rules on a High found in the last round;
- the demo gate is the verification step, and the leader (not a QA agent)
  drives it;
- an architectural unit always waits for the operator's ratification;
- at most three units are in flight.

| Standard | Owns |
|----------|------|
| [`workflow.md`](https://github.com/punt-labs/punt-kit/blob/main/standards/workflow.md) | The three loops, issue intake, tiers, missions, gates |
| [`pr-review.md`](https://github.com/punt-labs/punt-kit/blob/main/standards/pr-review.md) | Local and remote review, the merge gate, close-out |
| [`git.md`](https://github.com/punt-labs/punt-kit/blob/main/standards/git.md) | Branches, commit trailers, publishing mission records, the squash merge |

Read them from punt-kit's `main`, not from its working tree, which may be on
another branch. With `<punt-kit>` as the absolute path of that checkout, run
`git -C <punt-kit> fetch origin main`, then
`git -C <punt-kit> show origin/main:standards/git.md`. Read `workflow.md` §4
before selecting a batch, §5 before opening a PR, and §6 before writing a
mission contract.

Scope escalates up only: a mission that uncovers a bigger problem grows its
PR, and a PR that uncovers a new line of work files an issue. A defect found
while a PR is open is fixed in that PR, never sent back to the backlog.

## Roles

The operator owns requirements and design direction and rules on genuine
design forks. Claude runs everything else: the backlog, the missions, the
review cycles, the demos — including driving every interaction — and the
merges. The operator does no hands-on checks; nothing in these loops waits
for the operator to click, look, or test. Review of code is done by agents —
the local review agents before the PR, then Qodo on the PR. There is no human
review gate. The operator reads code in the IDE, but that inspection is
separate, feeds design discussion only, and nothing in these loops waits on
it.

## Lux is visual first

What a person sees on the Lux screen is the product. If the code is perfect
and the UI looks bad, the code is bad. Every rule below serves that.

1. **Look while you code, not after.** Whoever writes code that changes what
   the Display paints — worker or leader — runs the demo stack from that
   branch's own worktree (`uv run --extra display python -m tools.demo_stack
   start`; it paints on its own Xvfb display), shows the scene through the
   stack's Hub, takes `demo_stack screenshot`, and reads the PNG back after
   every change. The loop is change → screenshot → judge → change, and it
   runs before any gate.
2. **Show it the way an agent would.** Realistic data (real file names, real
   numbers, realistic row counts), the frame options a skill tells agents to
   use, and no hand-set `frame_size` unless the skill sets one. A demo scene
   that hides a defect — a fixed size that masks auto-fit, toy data that
   never clips — is itself a defect.
3. **Judge as a user.** Empty space, clipped or elided text, see-through or
   overlapping frames, a frame far larger or smaller than its content,
   misaligned columns, unreadable colour — any of these blocks the work, and
   it goes back to the author before gates run. Green gates never excuse a
   visible defect.
4. **Right code, verified.** The screenshot that counts comes from the
   branch's own code: the demo stack started from that worktree after its
   last commit. The operator's display, running some other build, is never
   evidence for a branch.
5. **Gates after looks.** `make check`, `make test-integration`, the ratchet
   audit, and local review run once the pixels look right — not instead of
   looking.
6. **Edge cases do not block.** A finding a normal user would never hit
   (fuzzed input, NaN, duplicate labels, hypothetical races) is dismissed in
   one line, whatever severity a reviewer gives it.
7. **Screenshots in the PR.** Every PR that changes what the Display paints
   embeds before and after screenshots.
8. **The operator's display is not a test bed.** Its window is never sent
   keystrokes or clicks, and no branch build is installed on it for testing.
   It is updated from `main` after merges.
9. **At most three units in flight.** No more than three PRs or workers at
   once; finish before starting more. Inside lux this cap overrides the
   workspace's wider concurrency allowance.

## Level 1 — The backlog loop

Run the loop in `workflow.md` §4: intake, validate, assess, select, close out.
It runs at session start and again whenever the current batch is done. In
short:

- **Intake.** Every GitHub issue, Dependabot alert, biff message and operator
  request becomes a Linear issue, or is closed at the door with a reason. A
  high or critical alert is a P1 issue at the front of the order. Poll with
  the `/loop` skill or sweep at session start.
- **Validate.** Before claiming an issue, confirm on current `main` that it is
  still real, not superseded, one rollback-coherent unit, and correctly linked
  to its blockers. Fix the issue or close it with the reason.
- **Assess.** Security severity, then broken user journeys, then the active
  epic, then debt that blocks throughput, then features.

Lux adds:

- **v1 scope before v2.** Issues labelled `v2` wait.
- **A batch is at most three units**, and at most three are in flight.
- **The batch recap goes by beadle-email.** It covers what the per-merge recaps
  do not: intake dispositions, issues closed at validation, order changes.
- **The operator is asked for a focus ruling only at a genuine fork**: two
  epics competing, a strategic pivot, or a drift in the debt-versus-feature
  balance. Sequencing inside a settled direction does not require asking.

## Level 2 — The PR loop

One iteration produces one merged pull request. Size it for throughput, not
purity (`workflow.md` §5, "Sizing"): several small issues batched together, or
one coherent slice of a larger one. The one structural constraint is that
whatever merges must revert together sensibly. An adjacent fix, a docs change
or a debt paydown is welcome in the same PR.

```text
function pr_loop(unit):

    # A. BUILD — missions, one at a time
    branch from main
    consult the decision log before any design or design proposal:
        grep '^## DES-' DESIGN.md for the topic; read every match in full
        cite the ADRs consulted in the contract, the design, and any
        proposal to the operator — no citation means the step was skipped
    if unit is architectural (new contract, new types, cross-cutting flow):
        design mission first, with no prescribed write-set
        leader reviews the design end-to-end
        substantive issues go to the operator as concrete decisions
        implementation waits for the operator's ratification
    for mission in unit:
        mission_loop(mission)             # Level 3
        # bug fixes are TDD: a failing test reproduces the defect first
        # coverage rises with every mission; z-spec gates concurrency work

    # B. FULL-DIFF VERIFICATION (local, before any PR exists)
    make check                            # full gate on the accumulated diff
    if local_review(full diff) is blocked: stop the unit until the
        operator rules                    # local_review: punt-kit pr-review.md

    # C. DEMO — the leader re-verifies the running system; looks were
    #    already judged while coding ("Lux is visual first")
    demo_stack start                      # from the branch's own worktree;
                                          # never the operator's display
    write down the expected outcome, then drive the real entry point
    capture machine evidence with the introspection tools, on both tiers:
        Hub store (scene_inspect, scene_ls, event_ls, error_ls) and
        Display state (display_info part="state")
    if rendering(pr): capture the pixels with demo_stack screenshot and READ
        the PNG back: the leader judges it as a user would — any visible
        defect sends the unit back to its author
    if interactive(pr): the leader drives the interaction on the demo stack
        (demo_stack click / click-element / key) and confirms the result
        from demo_stack events / inspect and a screenshot after it

    # D. SHIP
    mark the issue Done in Linear
    close or abandon every mission of the unit, then publish their records as
        the branch's last commit      # leader only; commands: git.md §7
    push; create the PR (description lists every mission id of the unit and
        carries the verification playbook and, when rendering(pr), embedded
        before/after screenshots)
        # every later push publishes the records again, as its last commit
    if the PR changes a file that is not demo_exempt:
        comment "demo confirmed: <demoed sha> interaction: leader|none"
            # <demoed sha> is the commit step C ran on: the head, or its
            #   ancestor when only demo_exempt files (such as the mission
            #   records) changed since; the body pastes the make
            #   demo-class summary; "leader" when interactive(pr) and the
            #   leader drove the interaction
        # a later push that changes a non-exempt file repeats step C on the
        #   new head and posts a new "demo confirmed:" comment (demo_ok)
        # Qodo reviews once, on open (.pr_agent.toml)
    schedule a background poll with /loop 3m  # never gh pr checks --watch,
                                              # never foreground sleep loops

# poll_tick, merge_gate, close_out, local_review, and every term they use
# (round, qodo_in, pending, finding, answered, reviewed_head,
# delta_head, escalation, ...) are specified once, in
# punt-kit/standards/pr-review.md, and model-checked in that repo's
# pr-review-model.tex. Run them exactly as
# written there. This repo adds only the lux-specific deltas:
#   - required CI checks: lint, test, docs, integration, check-oo, check-coupling
#   - CI failure: gh run view --log-failed; fix in this PR
#   - local_review (pr-review.md) runs before the PR and before every fix push
#   - merge is explicit squash on a satisfied gate (ExitPR); never auto-merge
#   - review rounds: lux caps local_review rounds and Qodo rounds together at
#     three per PR (reviewRounds); this replaces local_review's
#     four-fix-round limit and merge_gate's round(pr) <= 2
#   - a new High in the last round: the leader fixes it, or dismisses it when
#     no normal user would hit it; no escalation comment (this replaces
#     poll_tick's last-round escalation)
#   - a finding no normal user would hit is answered by a one-line dismissal
#   - close_out: branch delete in git.md §4 order, update the operator's
#     display from main, then the merge recap
#   - the demo gate is lux's form of pr-review.md's verification step
#     (verified_head / verified_ok); the leader drives every interaction
#     itself. Its terms are defined here, under lux's names:
#       interactive(pr) = the PR changes a file that reads input or decides
#                      what input does, as reported by make demo-class
#                      (tools/demo_class.py); the demo comment quotes its
#                      summary. The tool decides by AST for every .py under
#                      any source root (src/ or packages/<dist>/src/), and by
#                      package-relative path: wire/model/handlers/,
#                      wire/model/compositions/ and plugin/ are interactive.
#                      It prints one kind per path, by precedence: exempt,
#                      then interactive, then rendering
#       rendering(pr) = the PR changes a file under display/,
#                      wire/model/elements/, wire/model/compositions/,
#                      or applets/ of the punt_lux package, in any
#                      source root (src/ or packages/<dist>/src/) (which
#                      elements and layout are sent) — what the Display
#                      paints — as reported by make demo-class
#                      (tools/demo_class.py); the demo comment quotes its
#                      summary
#       demoed_head  = the commit named in the leader's latest
#                      "demo confirmed: <sha> interaction: leader|none" PR
#                      comment, newer than any "demo failed:" comment; posted
#                      once the demo passes on that commit: the leader drove
#                      the entry point and the introspection tools on the
#                      demo stack built from that commit, read the screenshot
#                      back when rendering(pr), pasted the make demo-class
#                      summary, and the comment says "interaction: leader"
#                      when the leader drove the interaction on that commit
#       demo_exempt(f) = f is *.md, under docs/, tests/, or .github/ (except
#                      .github/workflows/), or a ratchet file: an oo-,
#                      coupling- or suppression- baseline.json, audit.jsonl
#                      or relax.json under .punt-labs/oo-ratchet/, or a root
#                      .layer-baseline.json or .layer-audit.jsonl, or a
#                      published mission record: .punt-labs/ethos/missions.jsonl
#                      or a file under missions/, provenance/ or adrs/ in
#                      .punt-labs/ethos/; and is NOT
#                      under plugin/ — commands, skills,
#                      agents, and hooks there are behavior even when Markdown,
#                      because Claude Code executes them, and a workflow under
#                      .github/workflows/ is behavior that runs in CI
#       demo_confirmed(pr) = every file the PR changes is demo_exempt; or
#                      demoed_head exists and, when interactive(pr), its
#                      comment says "interaction: leader"
#       demo_ok(pr)  = every file the PR changes is demo_exempt, or
#                      demo_confirmed(pr) and demoed_head is the head or an
#                      ancestor of it and every file changed since it is
#                      demo_exempt
```

Entry and exit for one PR iteration, over the state defined in `workflow.md`
§2. `merge_gate` in the pseudocode is the pre-merge subset of these conditions;
`ExitPR` describes the state after close-out completes.

```text
EnterPR ≙ [ LoopState; unit : ℙ ISSUE |
  unit ⊆ claimed
  ∧ rollbackCoherent(unit)                -- reverts together sensibly
  ∧ inThroughputBand(unit)                -- above transaction cost,
                                          --   below reviewer degradation
  ∧ adrsConsulted(unit)                   -- the decision log was searched for
                                          --   the topic and the governing ADRs
                                          --   are cited
  ∧ (architectural(unit) ⇒ designStagePlanned(unit))  -- ratification is
                                          --   checked at the implementation
                                          --   mission (Level 3)
  ∧ #inFlightPRs < 3 ]                    -- at most three units in flight

ExitPR ≙ [ Δ LoopState; pr : PR |
  merged(pr)
  ∧ (localReviewClean(pr)                 -- a local round that left nothing
     ∨ reviewRounds(pr) = 3)              --   to fix, BEFORE the PR opened and
                                          --   before every fix push; or the
                                          --   cap reached (after it, the only
                                          --   findings that block are defects a
                                          --   user would hit in normal use)
  ∧ demoConfirmed(pr)                     -- every changed file is
                                          --   demo_exempt; or demoed_head
                                          --   exists and, when interactive(pr),
                                          --   its comment says "interaction:
                                          --   leader"; held BEFORE the PR
                                          --   opened
  ∧ ciGreen(head(pr))
  ∧ ¬ pending(pr)                         -- every requested review is in
  ∧ demoOk(pr)                            -- demo_ok held at the merge
  ∧ reviewedHead(pr) = head(pr)           -- merged code was reviewed, bot-
                                          --   authored PRs included
  ∧ (∀ f : findings(pr) • answered(f))    -- fixed on head, or reasoned
  ∧ reviewRounds(pr) ≤ 3                  -- local_review + Qodo rounds, per
                                          --   the lux delta above
  ∧ (rendering(pr) ⇒ screenshotsEmbedded(pr))  -- before/after in the PR
  ∧ unresolvedThreads(pr) = ∅
  ∧ openEscalations(pr) = ∅               -- each closed by a recorded ruling
  ∧ issuesOf(pr) ⊆ closed′
  ∧ (∀ m : missionsOf(pr) • recordIn(m, mergeCommit(pr)))
                                          -- git.md §7; true when the PR had
                                          --   no mission
  ∧ mergeRecapSent(pr) ]
```

### Local review before the PR

Full-diff local review is where issues die cheaply. A local round costs
seconds; a remote review cycle costs minutes to hours. `local_review`
(specified in punt-kit `standards/pr-review.md`)
runs `code-reviewer`, `silent-failure-hunter`, and Qodo's `start-pre-pr-review` (Qodo MCP) on the unit's
first full diff and on every fix diff of 20 lines or more; a fix diff under 20
lines gets Qodo's `start-pre-pr-review` alone. `djb` joins any diff that touches credentials,
secrets, or caller text that reaches a file, a log line, or a header — in lux
that is `src/punt_lux/trust/`, the identity headers, and the cross-host
listener — whatever the diff's size. Every fix diff goes through the same
loop before it is pushed, including fixes made for PR findings.

**Three feedback rounds per PR, total.** A round is one run of the review
agents (or one Qodo review) over a diff and its findings. Local rounds and
Qodo rounds count together, and the cap is three; this replaces
`local_review`'s four-fix-round limit and `merge_gate`'s `round(pr) <= 2`.
After the third round the only reviewer finding that blocks the merge is a
defect a user would hit in normal use, on screen or not. CI, the demo gate and
current mission records still block it. Any other finding is dismissed in one
line under "Lux is visual first", not fixed.

A fix made after the cap, such as a CI fix, still gets `local_review` and the
delta review that `pr-review.md` requires for a new head. Those runs do not
count as rounds, and only a defect a user would hit in normal use blocks the merge. The
commit that publishes mission records needs no `local_review`.

From the second round on, the review is scoped to what the diff changed:
regressions it introduces and Highs inside it. Without that boundary a
failure-focused reviewer walks outward into code the diff never touched and
the rounds do not converge. The three reviewers are not substitutes: run all
three. Qodo's local review is the
engine that later reviews the PR, so what it finds locally does not come back
as a PR round.

Every finding a user would hit in normal use is fixed in this PR. Any other finding is dismissed
in one line naming the finding and why a user would never hit it. Opening a
PR with such a finding unfixed is a procedural violation. Nothing is
deferred to an issue.

### Remote review: Qodo

Remote review is automated-only and runs on already-clean code, so findings
should be few. The full specification is
[`punt-kit/standards/pr-review.md`](https://github.com/punt-labs/punt-kit/blob/main/standards/pr-review.md);
this section names what lux does with it.

Qodo is the only remote reviewer (`.pr_agent.toml`). It reviews when the PR
opens and never on push. High findings post inline as threads, and the
`required_review_thread_resolution` ruleset rule makes each one block the
merge. Medium findings appear in the summary. Lows are dropped by
`comments_routing`.

Qodo's review at open is one round, and one `/agentic_review` is another;
both count toward the three-round cap. A second Qodo round runs only after a
High fix and only if the cap leaves room. A High found in the last round is
fixed if a user would hit it in normal use; otherwise it is dismissed under "Lux is visual
first".

There is no other remote reviewer. All review is Qodo's `start-pre-pr-review` and the local
review agents before the PR, then Qodo on the PR.

This holds only when two settings are in place: `.pr_agent.toml` is on
`main` (Qodo reads it from the default branch), and "Review every push" is
Disabled in the Qodo portal.

### The demo gate

The demo runs on the demo stack started from the PR branch's own worktree
(`uv run --extra display python -m tools.demo_stack start`), never on the
operator's display. It is a re-check: the author already iterated on the
screenshots while coding ("Lux is visual first"), so a demo that finds a
visible defect means the author skipped that loop.

The stack's commands are `start`, `status`, `show <scene-id> <elements.json>`,
`inspect`, `scenes`, `events`, `click`, `click-element`, `key`,
`screenshot <png>` and `stop` ([demo-stack.md](./demo-stack.md)).

`make check` passing means the code compiles and the tests pass. It does not
mean the feature works or looks right. Before any PR opens, the feature is
driven through its real entry point — `demo_stack show`, or an MCP or REST
call against the stack's Hub — with the expected outcome written down first, using the
scene an agent would actually send. Machine evidence comes from the
introspection tools on both tiers, because the Hub's stored state and the
Display's rendered state can diverge. When the change touches what the
Display paints (`rendering(pr)` above), the pixels are the primary evidence:
`demo_stack screenshot` writes the frame to a PNG and the leader reads it
back and judges it as a user would. A screenshot that disagrees with the
introspection snapshot is a defect, not noise. When every changed file is
`demo_exempt`, there is no demo and no demo comment; for a docs-only change,
markdownlint plus a read-through is the verification.

When the change touches the code that decides what a click, drag, key, focus
change, or dialog does (`interactive(pr)` above), the leader drives that
interaction on the demo stack (`demo_stack click`, `click-element`, `key`)
and confirms the outcome from `demo_stack events`, `demo_stack inspect`, and
a screenshot after it; the demo comment records
"interaction: leader". Otherwise it records "interaction: none". The operator
is never asked to drive a demo. The demo is a demo, not a diff, and the
leader runs it end to end.

After a merge, the leader updates the operator's display from `main` so the
operator sees every merged fix: `make restart` when the terminal wire version
or the snapshot version changed (it restarts the Hub, Display and terminal
daemon); otherwise `make reload && lux display restart`. Both keep terminal
sessions open, except that `make restart` ends them when the running daemon is
too old to hand over (ADR-0011). Neither is ever how a branch is tested.

## Level 3 — The mission loop (design, code, test)

Run the loop in `workflow.md` §6: contract, dispatch, work, evaluate, repeat
until a round is clean, close. Its entry and exit conditions apply. Lux adds:

- **One worker at a time in a shared worktree**, and the next mission of a
  unit starts only when the current one is closed.
- **An architectural unit's implementation waits for the operator's
  ratification**, even when the leader's design review finds nothing.
- **The worker looks as it codes.** Rendering work is screenshotted on the demo
  stack after every change and judged as a user would, before any gate.
- **Concurrency, lock and stateful-protocol work is model-checked before
  implementation** ([formal-verification.md](./formal-verification.md)).

### Who does what

- **The leader owns the workflow:** the backlog, contracts, dispatch,
  monitoring, the local review agents, the demo, and every git and GitHub
  operation, including publishing mission records. The leader does not write
  production code.
- **The worker owns the work:** the design decisions its contract leaves open,
  the tests, the implementation, and local commits on the current branch. A
  worker never creates branches, pushes, opens PRs, commits mission records or
  touches review threads. Putting those in a worker's prompt is a contract
  defect.
- **The evaluator** is always a different specialist from the worker, and
  reviews the result before the leader accepts it.
- **Mechanical fixes for remote review findings go to a bare agent**, without a
  mission. The leader pushes and resolves the thread. A fix that changes a
  design (new classes, moved responsibilities, a ratchet regression) is a
  mission with an evaluator, whatever review raised it. This is the only
  delegation that is not a mission.

### The lifecycle

1. **Contract.** The leader writes the mission contract: the problem, the
   invariants, the quality bar, and the commit discipline — one commit per
   logical step, each passing `make check`, never more than thirty minutes of
   work uncommitted. A design mission's contract never prescribes a
   write-set; the specialist decides what to create, split, or extract. For
   protocol or data work the contract cites the OO rules with an example,
   because sub-agents revert to procedural habits when the prompt is not
   explicit. Every design contract lists the `DESIGN.md` entries that bound
   the work, and every design result states which ADRs it builds on or
   supersedes — a design that cites none on a topic the log covers is
   returned unread.

   Every implementation contract carries the **standing worker contract**
   below verbatim. The leader does not paraphrase it per round: rules
   rewritten from memory each time drift, and a worker reads a missing rule as
   permission.

   > **Goal.** Good SOLID object-oriented design, stated as responsibilities:
   > which object owns what, who depends on what. The OO and coupling ratchet
   > numbers are *signals* of that design, never targets. A change that moves
   > a number without improving responsibilities — a grab-bag class, a bundle
   > of collaborators handed out for callers to reach through, a second facade
   > forwarding to the first — is rejected even when the gate goes green.
   >
   > **Forbidden.** Writing `.punt-labs/oo-ratchet/oo-baseline.json`, `.punt-labs/oo-ratchet/oo-audit.jsonl`,
   > `.punt-labs/oo-ratchet/coupling-baseline.json`, or `.punt-labs/oo-ratchet/coupling-audit.jsonl` by any means
   > other than `make update-oo` / `make update-coupling`. Running
   > `rebaseline --file` (a bless) at all — it is the leader's act alone,
   > under DES-096/097. Restoring any file from git (`git show REV:path >
   > path`, `checkout --`, `restore`, `reset`, `stash`), `rm`, `clean`, or
   > switching branches. Pushing, or touching a PR. Calling MCP tools.
   > Piping a gate through `head`, `tail`, or `grep`. `make restart`,
   > `make reload`, and `lux display ...` — they touch the operator's live
   > display.
   >
   > **Look as you code.** When the work changes what the Display paints, run
   > the demo stack from your own worktree (`uv run --extra display python
   > -m tools.demo_stack start|show <scene-id> <elements.json>|screenshot <abs.png>|stop`), show the scene an
   > agent would send — realistic data, no hand-set `frame_size` — and read
   > the screenshot after every change. Iterate until a user would find it
   > clean: no clipped text, no large empty space, no overlap, aligned and
   > readable. Only then run the gates. Report the final screenshot paths.
   >
   > **On any ratchet regression: stop.** Do not extract a class to move the
   > number, do not bless, do not commit. Report the design and the numbers
   > to the leader, who decides.
   >
   > **Evidence, not claims.** Run `make check` with output saved to a file
   > under `.tmp/`; cite the file and its final summary line. A commit is
   > made only after that file shows exit 0. The evaluator and the leader
   > re-run it; a report that disagrees with their run rejects the work.

   No contract sets a numeric target for a ratchet metric ("LCOM at or below
   X"). Stating the number as the goal is what produces the number-chasing
   the contract forbids.
2. **Dispatch is two operations.** Creating the mission writes the contract;
   a separate background agent spawn starts the worker. Verify the worker is
   actually running.
3. **The worker executes.** Tests lead: a bug fix starts from a failing test
   that reproduces the defect. The test count never goes down. Every commit
   passes `make check` — zero exceptions, zero suppressions.
4. **The leader monitors by the filesystem, never by git activity.** An empty
   commit log is never a reason to intervene, commit by proxy, or stop the
   agent. Only a genuine stall — no file changes over a long window and no
   response to a status message — justifies taking over. Monitoring is silent:
   concrete facts or action, no narration of the wait.
5. **Result and evaluation.** The worker submits its result; the evaluator
   reviews it; reflect-and-advance rounds continue until the evaluator
   accepts.
6. **The leader verifies and closes.** Check the result against the
   contract: look first — start the demo stack from the worker's worktree,
   show the realistic scene, read the screenshot, and return any visible
   defect before anything else. Then `make test` against the source, and
   exercise the change through its real entry point on that stack with
   expected output written first — one invalid input, one missing dependency,
   one boundary.
   Run the applicable local review agents on the mission diff and fix every
   finding a user would hit in normal use; dismiss the rest in one line (the finding, and why
   no user would hit it). If the result raises a design
   question, it goes to the operator as a concrete decision — with a
   recommendation — before any dependent mission dispatches. Then close the
   mission.

   **Never accept a worker's report on its own word.** For every worker
   commit, the leader runs `make check` itself and audits the ratchet files
   against `main`:

   ```bash
   git diff main...HEAD -- .punt-labs/oo-ratchet/oo-audit.jsonl .punt-labs/oo-ratchet/coupling-audit.jsonl
   git log -p main..HEAD -- .punt-labs/oo-ratchet/oo-audit.jsonl .punt-labs/oo-ratchet/coupling-audit.jsonl
   git diff main...HEAD -- .punt-labs/oo-ratchet/oo-baseline.json .punt-labs/oo-ratchet/coupling-baseline.json
   ```

   The commit is untampered only if all three hold:

   1. **Append-only.** The audit logs gain lines only at the end — no `-`
      line or changed line in any commit. A deleted or rewritten entry is a
      rewritten history.
   2. **Every appended line passed.** Each new audit line reads
      `"verdict":"pass"`, or `"verdict":"rebaseline-files"` for a leader's
      bless. A `"fail"` line means the ratchet failed and the commit landed
      anyway. A refused update writes a `"fail"` line with empty deltas. That
      line is acceptable in two cases only. First, a refusal of a touched
      file that a later `"rebaseline-files"` line in the same commit blesses.
      Second, a refusal of files the commit did not touch, whose regression
      is already on `main`, provided `make check` passes at that commit. The
      second case is debt, not a pass: the refused files are fixed in the
      same PR, so `main` stops writing such lines. Workers find regressions
      with `make check` and run the update targets only once it is clean or
      blessed.
   3. **Baselines match the audit.** Every metric that moved in a baseline
      file appears as a delta in an appended audit line (`deltas`, or
      `improved` for bulk-bless improvements). A baseline change no
      audit line accounts for was not written by the tool.

   Any failure rejects the commit: the worker's result is returned, not
   repaired by the leader, and the report is treated as untrustworthy.

## Invariants

1. **Linear is the single funnel.** Every piece of work is an issue before it
   is anything else; external queues (issues, alerts) drain into it at
   intake.
2. **A satisfied merge gate means merge now.** The gate is the only path to a
   merge, and nothing waits once it passes. Merge is always explicit — never
   auto-merge, never an admin override.
3. **Do or do not.** A finding is fixed in this PR or dismissed with a
   reason, the moment it arrives. It is never deferred to an issue or a
   follow-up PR. A thread is resolved only once it is answered per
   `answered(f)`, one by one, never in bulk.
4. **A push restarts CI, not review.** Review rounds, local and remote
   together, are at most three per PR. After that the only reviewer finding
   that blocks the merge is a defect a user would hit in normal use; CI, the
   demo gate and current mission records still block it.
5. **Defects flow inward, scope flows outward.** A defect found while a PR is
   open is fixed in that PR. Only genuinely new lines of work become issues.
6. **Visual first.** How it looks on screen is judged while coding, from the
   branch's own code, before any gate; a visible defect blocks the merge and
   green gates never excuse one. The operator gates direction only — never
   diffs, sequencing, pixels, or interactions; the leader drives every demo.
7. **Close-out is inside the loop.** The recap email, branch hygiene,
   updating the operator's display from `main`, and starting the next unit
   are steps of the loop, not afterthoughts.
8. **Mission records merge with the work.** The PR that merges a mission's
   work carries that mission's record. The operator never has to ask for it.
