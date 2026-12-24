# Terminal bytes through the Hub: spike findings

Status: spike result, for the operator to rule on. Throwaway code; only this
document is meant to merge. Raw numbers are in
`spikes/terminal-via-hub/results/`. Expectations were written before the runs:
`spikes/terminal-via-hub/EXPECTATIONS.md`.

## The question

Is carrying a terminal's output and input through the Hub viable, and what does
it cost?

Today the Display reads terminal bytes straight from luxd-pty over a local Unix
socket (ADR-0007, `docs/architecture/terminal-lifecycle.md`). ADR-0007 rejected
routing bytes through the Hub because it "would add a hop to every keystroke and
frame", without measuring it. The target topology
(`target/topology.md`, `target/crosshost.md`) has many clients per Hub and many
Hubs per Display, across hosts. A Display on another host cannot dial a Unix
socket on the daemon's host.

## Answer

Yes, it is viable on one host, and the hop is cheap. Every number below was
measured on a shared, loaded machine (load average 3 to 30 on 8 cores), direct
and via-Hub runs interleaved.

- Keystroke round trip, quiet: p50 7.45 ms direct, 7.60 ms via the Hub (Unix),
  7.71 ms via the Hub (TLS). The hop adds about 0.15 to 0.3 ms at the median.
- Real terminal output is limited by the daemon and the viewer, not by the Hub.
  The Hub relay moves 1.5 GB/s on a synthetic upstream (Unix leg), 590 MB/s
  over TLS. The real daemon delivers about 14 MB/s to a Python viewer on all
  three legs.
- Unrelated Hub operations stay fast during a flood (p95 6.6 ms against 6.4 ms
  with the terminal on the direct socket).
- Two things the spike did not settle, listed under Open decisions: keystroke
  p95 under flood (inconclusive) and Hub restart mid-stream (not run).

## What was built

All code is throwaway, on branch `docs/pty-hub-connection`.

| File | What it does |
|------|--------------|
| `src/punt_lux/hub/terminal_relay/relay.py` | `TerminalRelay`: runs inside luxd-hub on its own event loop. Accepts a Display leg (Unix socket, or TCP with TLS). For each connection it dials luxd-pty's Unix socket and copies bytes both ways with `asyncio` streams. `RelayConfig` reads `LUX_SPIKE_RELAY_*` environment variables. `RelayStats` counts bytes and the largest buffer seen. |
| `src/punt_lux/hub/hub_lifespan.py` | Starts and stops the relay with the Hub, and writes a stats line every 0.5 s (Hub CPU, RSS, relay counters). This file is outside the mission's write set; it is the only way to run the relay on the Hub's real loop. |
| `spikes/terminal-via-hub/stack.py` | Starts a private luxd-pty, luxd-hub (with relay) and a synthetic upstream under `/tmp`, with a private `HOME`. Takes the bind host as an argument. |
| `spikes/terminal-via-hub/bench.py` | A headless viewer that speaks the real stream protocol: `HelloRequest`, `NewRequest`, `AttachRequest`, `SNAPSHOT_START`/`SNAPSHOT` adopted through `SnapshotTransfer`, `CREDIT` acks per frame, input `DATA` frames, `KillRequest`, `ListRequest`. Modes: latency, throughput, ceiling, attach, many1, many8, hubidle, inthru, keyrate. It takes `--host` and `--cert` so it can run on another machine. |
| `spikes/terminal-via-hub/blaster.py`, `sink.py` | A synthetic upstream that sends frames as fast as read; a program that reads raw stdin, hashes it and reports progress. |
| `spikes/terminal-via-hub/run_all.py`, `summarize.py` | Interleaved driver (each repetition rotates which leg goes first) and the table generator. |

Design choice: the relay is a byte pipe. It does not parse the stream protocol.
Frames, credit windows, snapshots and acks pass through unchanged, so the daemon
and the Display needed no changes for the relay. The Display leg was tested with
a headless viewer, not the real Display; the real Display only needs its
`LUX_PTY_SOCKET` pointed at the relay socket. The spike did not run the real
Display (see the first open decision).

Legs, and why: the daemon leg is luxd-pty's existing Unix socket, unchanged. The
Display leg is a new listener, because the Hub's `/ws` and Hub-to-Display
sockets carry scene frames with sequence numbers and acks, and mixing a
byte-heavy stream into them would make a flood delay scene updates. A new
listener on the Hub's loop keeps the daemon's protocol untouched and answers the
question about the hop itself.

### Setup that matters for reading the numbers

- Machine: shared, 8 cores, load average recorded per run (the tables give the
  range). Runs under `nice -n 5`.
- Python viewer, in one process. It decodes frames and acks each one, like the
  Display. It is itself slow (about 14 MB/s of decoded output).
- The daemon, when the viewer lags, drops skipped output and sends a snapshot
  reset instead (`SNAPSHOT_START`). Under flood 5 to 15 percent of keystroke
  echoes never arrive as `DATA` on any leg because the screen state absorbed
  them. This is existing daemon behaviour and the same on all legs.
- First-pass runs (`results/first-pass/`) used a probe that stopped at the first
  lost echo, so flood latency failed; those files are kept. Phases 1b, 2, 4 and
  5 were rerun after the fix. The second pass ran at load 3 to 4, the first at
  load 6 to 30.

## Measurements

Expectation, method, result, verdict. `n` is runs per leg; each number is the
median across runs. Full tables: `results/summary.md`.

### 1a. Keystroke round trip, quiet

- Expected: daemon cadence dominates (about 8 ms); hop adds under 1 ms.
- Method: 2000 single-byte keystrokes per run into `stty raw -echo; exec cat`,
  echo seen at the viewer. 5 runs per leg, interleaved. Load 5 to 17.

| Leg | p50 ms | p95 ms | p99 ms |
|-----|--------|--------|--------|
| direct | 7.45 | 8.57 | 13.83 |
| Hub, Unix | 7.60 | 8.23 | 9.76 |
| Hub, TLS | 7.71 | 7.98 | 8.88 |

Verdict: added p95 is within noise (the p95 ranges overlap: 7.7 to 12.2
direct, 7.8 to 13.3 Hub Unix). Pass the 2 ms line. Added p50: 0.15 ms (Unix),
0.26 ms (TLS).

### 1b. Keystroke round trip while the program floods output

- Expected: echo queues behind flood bytes; the 5 ms line at risk.
- Method: `yes` flooding in the same terminal as raw `cat`; 500 probe keystrokes
  per run, 4 runs per leg (2000 per leg in total). Load 3.3 to 7.1. About 14
  percent of probes were absorbed by snapshot resets on every leg (not echoed);
  they are not in the latency numbers.

| Leg | p50 ms | p95 ms (median) | p95 range over runs | p99 ms |
|-----|--------|-----------------|---------------------|--------|
| direct | 14.41 | 19.26 | 17.7 to 43.0 | 52.56 |
| Hub, Unix | 14.50 | 30.36 | 17.8 to 70.6 | 48.52 |
| Hub, TLS | 14.41 | 22.26 | 18.0 to 30.6 | 68.49 |

Verdict: median unchanged (+0.1 ms). The p95 difference (+11 ms Unix, +3 ms TLS)
is bigger than the 5 ms line but the runs overlap widely and each leg has only
4 runs. Inconclusive; I will not call it a pass. A first-pass run at load 9 to
12 (`results/first-pass/hub_flood1.jsonl`) showed Hub echo p95 224 ms against
60 ms direct, but with only 0 to 3 echoes per run, so it is not evidence. The
likely mechanism is buffering: the relay can hold up to 3 buffers of 256 KiB
(max seen 848 KiB) ahead of a keystroke's echo. `LUX_SPIKE_RELAY_BUF` shrinks
them; I did not run that comparison (out of time).

### 2. Output throughput, real daemon

- Expected: relay not the bottleneck; 70 to 100 percent of direct.
- Method: `head -c 210000000 /dev/zero | tr '\0' x`; time to the last byte at the
  viewer; completion by the program's own timestamp plus 0.3 s of viewer quiet.
  4 runs per leg, load 3.1 to 3.4.

| Leg | seconds | MB delivered of 210 | MB/s delivered | snapshot resets | drain after program ms |
|-----|---------|---------------------|----------------|-----------------|------------------------|
| direct | 1.43 | 19.9 | 14.0 | 42 | 9.1 |
| Hub, Unix | 1.43 | 21.4 | 14.8 | 42 | 7.4 |
| Hub, TLS | 1.42 | 21.4 | 15.1 | 42 | 8.5 |

Verdict: pass, ratio 1.0 on all legs. At this load the daemon swallows the 210
MB in 1.4 s and the viewer sees about 20 MB plus snapshots, so "bytes delivered
per second" measures the Python viewer, not the transport. First pass at load
25 to 30 (`results/first-pass/throughput.jsonl`, a different completion rule):
8.5 s direct, 9.3 s Unix, 5.9 s TLS, 140 / 131 / 92 MB delivered, again no
Hub penalty visible against load noise.

### 2b. Relay ceiling (added)

- Expected: Unix leg 150 to 400 MB/s; TLS 80 to 200 MB/s.
- Method: synthetic upstream, no emulator or shell, viewer does no decoding,
  2000 MB per run, 4 runs per leg, load 9.4 to 11.

| Leg | MB/s | Viewer CPU s | Hub CPU s |
|-----|------|--------------|-----------|
| direct | 1874 | 0.91 | 0.00 |
| Hub, Unix | 1535 | 0.95 | 1.15 |
| Hub, TLS | 591 | 3.48 | 2.49 |

Verdict: better than expected. The Hub Unix leg is 82 percent of the raw socket
and costs 1.15 CPU-seconds per 2000 MB. TLS is 32 percent of the raw socket. The
real daemon produces roughly 1 percent of the Unix-leg ceiling, so the relay is
not the limit for one terminal or eight.

### 3. Attach to adopted snapshot

- Expected: under 2 ms added empty; under 10 percent with history.
- Method: 30 attaches per run, new connection each, 4 runs per leg, load 6.5 to 8.3.
  The "10,000 lines" case ran `seq 1 10000` first.

| Screen | Leg | p50 ms | p95 ms | Snapshot KiB |
|--------|-----|--------|--------|--------------|
| empty | direct | 0.60 | 0.80 | 1.1 |
| empty | Hub, Unix | 0.78 | 1.17 | 1.1 |
| empty | Hub, TLS | 1.07 | 1.94 | 1.1 |
| 10,000 lines | direct | 1.38 | 2.55 | 6.3 |
| 10,000 lines | Hub, Unix | 1.44 | 3.82 | 6.3 |
| 10,000 lines | Hub, TLS | 1.88 | 3.68 | 6.4 |

Verdict: pass. Added p50: 0.18 ms (Unix), 0.47 ms (TLS) empty. Note: the
snapshot is only 6 KiB after 10,000 lines, so it carries the visible screen,
not the history; attach time with a large scrollback was therefore not
exercised.

### 4. Cost to the Hub

- Expected: Hub operation p95 rises to 10 to 40 ms; 30 to 70 percent of a core.
- Method: a separate process issues `PUT /scenes/probe` (scene show) and
  `GET /display/link` (the Hub-local stand-in for ping; the real `ping` needs a
  Display) every 20 ms for 25 s while one terminal floods. 4 runs per leg.
  "direct" is the control: same flood, Hub not in the path. Load 3.0 to 4.2.
  The probe loop itself costs the Hub about 24 percent of a core, so only the
  difference between rows is meaningful.

| Scenario | Leg | show p50 / p95 ms | ping p50 / p95 ms | Hub CPU % | RSS growth MB |
|----------|-----|-------------------|-------------------|-----------|---------------|
| idle | direct | 7.54 / 14.79 | 2.06 / 5.18 | 25.9 | 0.09 |
| idle | Hub relay | 6.44 / 12.98 | 1.74 / 3.56 | 24.8 | 0.11 |
| 1 flood | direct | 5.46 / 6.36 | 1.35 / 1.78 | 23.5 | 0.14 |
| 1 flood | Hub relay | 5.63 / 6.58 | 1.38 / 1.86 | 27.9 | 0.14 |

Verdict: pass the 50 ms line with a wide margin (6.6 ms). The relay adds about
4 points of one core for 19 MB/s. Memory: the Hub's RSS stayed within 116 to
129 MB over about 40 minutes of mixed load (`results/hub-stats-c2.txt`) and 116
to 123 MB over three hours (`hub-stats-c3.txt`); this is not a soak test, but
no growth trend. The first pass at load 7 to 13 gave show p95 26.5 (direct) and
30.3 (relay), ping p95 7.6 and 10.3: higher, still under 50 ms.

### 5. Many terminals

- Expected: Hub near one full core; unrelated p95 above 50 ms; fail.
- Method: as 4, with 8 terminals flooding on one connection. 3 runs per leg.

| Leg | show p95 ms | ping p95 ms | Hub CPU % | aggregate flood MB/s |
|-----|-------------|-------------|-----------|----------------------|
| direct | 6.39 | 1.79 | 23.6 | 2.61 |
| Hub relay | 6.50 | 1.85 | 24.7 | 2.73 |

Verdict: my expectation was wrong; pass. Eight floods deliver only 2.7 MB/s in
total because the Python viewer and daemon saturate long before the relay does.
Keystroke latency with 8 terminals flooding was not measured validly: the probe
got 0 to 5 echoes per run, because the viewer was so far behind that the daemon
absorbed most echoes into snapshots. I report no latency number for it. A real
Display (C-speed painting, a faster consumer) would deliver more bytes, so the
relay load there would be higher than measured here; the ceiling in 2b bounds it.

### 6. Second transport: TLS over TCP on loopback

Results are in the rows above (the "TLS" legs): quiet p50 +0.26 ms; flood p50
equal; throughput equal; ceiling 591 MB/s; attach +0.47 ms; hash-checked input
intact. A true two-host run is out of reach from here. A two-host run would add:
real round-trip time and jitter on every keystroke (one extra network round trip
if the Display is remote from the daemon and Hub together, or two if all three
are on different hosts); loss and head-of-line blocking on TCP; limited
bandwidth against the flood; certificate trust and identity checks (loopback
used a self-signed certificate and no client authentication); Hub-to-Display
reconnect after a network drop. `stack.py` takes a bind host and `bench.py`
takes `--host` and `--cert` so it can be repeated across machines; the direct
leg exists only on the daemon's host.

### 7a. Input: a large paste (added)

- Expected: a 1 MB burst fits the daemon's 1 MiB input queue; a 10 MB burst
  does not; windowed 10 MB arrives intact.
- Method: paste into `sink.py`, which reads raw stdin and hashes it; sender uses
  64 KiB `DATA` frames; "windowed" keeps at most 512 KiB unacknowledged using
  the sink's progress marks. Hash compared at both ends. 3 to 4 runs per leg.

| Case | Leg | Intact | MB/s into the program | Seconds |
|------|-----|--------|-----------------------|---------|
| 1 MB burst | direct / Unix / TLS | 3 of 3 each | 2.73 / 2.80 / 2.66 | 0.37 / 0.37 / 0.39 |
| 1 MB windowed | direct / Unix / TLS | 4 of 4 each | 2.84 / 2.74 / 2.64 | 0.36 / 0.37 / 0.39 |
| 10 MB windowed | direct / Unix / TLS | 4 of 4 each | 2.73 / 2.66 / 2.52 | 3.70 / 3.77 / 3.99 |
| 10 MB burst | direct / Unix / TLS | 0 of 3 each | | connection broken |

Verdict: no byte lost or reordered when the sender respects the window. The Hub
leg is 3 percent (Unix) and 8 percent (TLS) slower than direct. Input is slow
everywhere (about 2.7 MB/s) because of the daemon's input pump, not the Hub.
Existing defect on every leg including today's direct path: the Display writes
a paste without flow control and the daemon's input queue holds 1 MiB, so a
paste of 10 MB breaks the connection (broken pipe / reset). That is a defect to
fix regardless of the Hub decision.

### 7b. Input: keystroke rate (added)

- Expected: delivered rate equals sent rate; latency climbs first at 1000 per
  second.
- Method: open-loop single keystrokes at a fixed rate for 20 s, 3 runs per leg,
  round trip through `cat`, order and loss checked.

| Sent/s | Leg | Delivered/s | Lost / reordered | p50 ms | p95 ms | p99 ms |
|--------|-----|-------------|------------------|--------|--------|--------|
| 30 | direct | 30.04 | 0 / no | 7.49 | 7.73 | 7.87 |
| 30 | Hub, Unix | 30.04 | 0 / no | 7.72 | 7.91 | 8.31 |
| 30 | Hub, TLS | 30.04 | 0 / no | 7.91 | 8.18 | 8.49 |
| 100 | direct | 100.01 | 0 / no | 7.48 | 7.64 | 7.78 |
| 100 | Hub, Unix | 100.01 | 0 / no | 7.60 | 7.79 | 7.91 |
| 100 | Hub, TLS | 100.01 | 0 / no | 7.81 | 8.04 | 8.18 |
| 500 | direct | 499.98 | 0 / no | 3.31 | 4.42 | 4.68 |
| 500 | Hub, Unix | 499.98 | 0 / no | 3.48 | 4.56 | 5.06 |
| 500 | Hub, TLS | 499.98 | 0 / no | 3.66 | 4.78 | 5.24 |
| 1000 | direct | 999.84 | 0 / no | 3.36 | 4.41 | 4.64 |
| 1000 | Hub, Unix | 999.83 | 0 / no | 3.61 | 5.18 | 7.00 |
| 1000 | Hub, TLS | 999.85 | 0 / no | 3.75 | 5.22 | 7.50 |

Verdict: no loss, no reordering, delivered equals sent at every rate and leg.
Latency does not climb with rate up to 1000 per second on any leg (it falls
from about 7.5 ms to about 3.4 ms once keystrokes arrive faster than the
daemon's idle cadence). The Hub adds 0.1 to 0.25 ms at p50 (Unix), 0.3 to 0.4
ms (TLS), and up to 0.8 ms at p95 at 1000 per second. I did not find the rate at
which latency starts to climb; it is above 1000 per second for a human, and the
Python sender is the limit there. A paste is the high-rate case, and 7a covers
it.

## Pass lines

| Line | Result |
|------|--------|
| Added keystroke p95 at most 2 ms, quiet | Pass: within noise, p50 +0.15 ms |
| Added keystroke p95 at most 5 ms, under flood | Inconclusive: median p95 +11 ms Unix, +3 ms TLS, p50 unchanged, ranges overlap, 4 runs each |
| Throughput via Hub at least half of direct | Pass: ratio 1.0 real daemon; 0.82 raw ceiling (Unix), 0.32 raw ceiling (TLS, far above what the daemon produces) |
| No unrelated Hub operation p95 above 50 ms during a flood | Pass: 6.6 ms (1 terminal), 6.5 ms (8 terminals); 30 ms at load 7 to 13 |
| No unbounded Hub memory growth | Pass for what was run: relay buffers capped at 848 KiB, RSS flat over hours; no long soak |

## What breaks or needs a decision

1. Real Display not run. The spike used a headless viewer speaking the real
   protocol. The first success criterion (a running shell visible in a Display
   through the Hub) is not met: I did not start Xvfb and a Display with
   `LUX_PTY_SOCKET` pointed at the relay. Expected to work, since the Display
   dials that path, but unproven.
2. Back-pressure across two legs. The credit window is end to end (the relay
   never parses frames), so the daemon still stops sending when the viewer stops
   acking. The Hub holds at most two write buffers and one read buffer per
   connection: 848 KiB was the largest seen with 256 KiB limits. That is a
   bound, but it queues bytes ahead of a keystroke echo; shrinking the limits to
   a few KiB would cut it (the knob exists, untested).
3. Hub restart mid-stream: not tested. From the code: both legs of every
   relayed connection close; the Display's terminal link reports
   `TerminalDown`, marks sessions disconnected and redials after 1 s
   (`RedialPolicy`); sessions survive in the daemon (ADR-0007), and the Display
   re-attaches and adopts a snapshot. Today a Hub restart does not touch the
   terminal link at all. Through the Hub, a Hub restart would blank every
   terminal for about a second. Needs a test before a decision.
4. Authentication of the daemon leg. The spike dials a Unix socket owned by
   the same user, as the Display does today (`PeerCredentials.require_same_user`).
   For another host the Hub-to-daemon leg is still local, but the Display leg
   becomes TCP: it needs the Hub's existing identity and TLS rules, and the
   spike used a self-signed certificate with no client authentication. A byte
   relay also means the Hub cannot refuse a frame by session or kind; it sees
   no structure.
5. Should the direct socket stay as a same-host fast path? The measurements say
   no: the hop costs 0.15 to 0.3 ms at p50. Two paths mean two code paths and
   two sets of failure behaviour; the hop gains nothing a user can see.
6. Existing defect found: a paste above 1 MiB breaks the connection on every
   path (7a). The Display writes input without flow control.
7. Daemon drops output under load (snapshot resets). Existing behaviour, same on
   all legs, but it makes "throughput" and flood-keystroke numbers harder to
   read; any production benchmark needs the real Display's consumer speed.

## Recommendation

Route terminal bytes through the Hub, and drop the direct socket for the Display.
The hop costs about 0.2 ms per keystroke and nothing visible in throughput,
attach or Hub responsiveness; a TLS leg costs about 0.3 ms more and 15 MB/s of
real-terminal throughput is unaffected. It is the only design that works when
the Display is on another host, and keeping the direct socket as well buys no
measurable benefit.

Before the operator rules, three things need to be run (they were not in this
spike): the real Display through the relay, Hub restart mid-stream, and the
tuned-buffer flood-latency comparison. Do not rule on keystroke latency under
flood from this data. Separately, fix the paste-over-1-MiB break; it does not
depend on this decision.

If the operator rules for the Hub path, build the relay as a framed one rather
than the spike's byte pipe only if per-session authorization is wanted; for
latency and throughput the byte pipe is sufficient.
