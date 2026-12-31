# Terminal bytes through the Hub: spike findings

Status: spike result, ruled on by the operator on 2026-12-24 (see Ruling). The
spike's code is throwaway and stays on branch `docs/pty-hub-connection`; only
this document merges. The paths under `spikes/terminal-via-hub/` below are on
that branch: raw numbers in `results/`, and the expectations written before the
runs in `EXPECTATIONS.md`.

Since PL-2662 and PL-2663 the Display reaches `luxd-pty` through the Hub's
byte-pipe relay on a local Unix socket, without waiting for mutual TLS as the
recommendation below proposed. The findings describe the code as it was when the
spike ran. Restart recovery (PL-2664) and final cleanup (PL-2665) have not
shipped.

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

Yes, it is viable, on one host and across two, and the hop is cheap. Unless a
section says otherwise, the numbers were measured on a shared, loaded machine
(load average 3 to 30 on 8 cores), direct and via-Hub runs interleaved.

- Across two hosts the network sets the keystroke latency and the Hub hop is
  not visible in it: p50 19.8 ms on the direct socket and 19.8 ms via the Hub
  over the same link. On a second, quiet machine the Hub adds at most 0.5 ms at
  p95, quiet or under flood (section 11).

- Keystroke round trip, quiet: p50 7.45 ms direct, 7.60 ms via the Hub (Unix),
  7.71 ms via the Hub (TLS). The hop adds about 0.15 to 0.3 ms at the median.
- Real terminal output is limited by the daemon and the viewer, not by the Hub.
  The Hub relay moves 1.5 GB/s on a synthetic upstream (Unix leg), 590 MB/s
  over TLS. The real daemon delivers about 14 MB/s to a Python viewer on all
  three legs.
- Unrelated Hub operations stay fast during a flood (p95 6.6 ms against 6.4 ms
  with the terminal on the direct socket).
- A real `luxd-display` on its own Xvfb display, with `LUX_PTY_SOCKET` pointing
  at the relay, shows a shell and a command's output. The Display holds no
  connection to the daemon's own socket (section 8).
- Hub restart: terminal output stops for as long as the Hub is down, the
  Display shows a "disconnected" banner, and its terminal link redials 1.1 s
  after the Hub is back (measured with a 3 s outage). On both paths the frames
  then disappear and the terminal frame returns 4.8 to 6.5 s after the Hub is
  up. The session, scrollback and running program survive. Keystrokes typed
  while the Hub is down are lost; on the direct socket they are delivered
  (section 9).
- Keystroke round trip under flood: p95 about 16 ms on all four legs. Median
  added p95 is +0.4 ms (default buffers), -0.9 ms (16 KiB) and +0.4 ms (4 KiB),
  against a 5 ms line. Run counts are 2 or 3 per leg, not 12 (section 1b).
- The fixed 7.4 ms quiet round trip is the daemon's 5 ms `select` timeout, not
  the Hub (section 10).

## What was built

The paths below refer to the throwaway experiment on branch
`docs/pty-hub-connection`, not to runnable harness files on `main`.
The later [production terminal tunnel](../../src/punt_lux/hub/terminal_tunnel.py)
implements the ruling: the Hub dials the Display and pipes the terminal
stream to its local daemon.

| File | What it does |
|------|--------------|
| `src/punt_lux/hub/terminal_relay/relay.py` | `TerminalRelay`: runs inside luxd-hub on its own event loop. Accepts a Display leg (Unix socket, or TCP with TLS). For each connection it dials luxd-pty's Unix socket and copies bytes both ways with `asyncio` streams. `RelayConfig` reads `LUX_SPIKE_RELAY_*` environment variables. `RelayStats` counts bytes and the largest buffer seen. |
| `src/punt_lux/hub/hub_lifespan.py` | Starts and stops the relay with the Hub, and writes a stats line every 0.5 s (Hub CPU, RSS, relay counters). This file is outside the mission's write set; it is the only way to run the relay on the Hub's real loop. |
| `spikes/terminal-via-hub/stack.py` | Starts a private luxd-pty, luxd-hub (with relay) and a synthetic upstream under `/tmp`, with a private `HOME`. Takes the bind host as an argument. |
| `spikes/terminal-via-hub/bench.py` | A headless viewer that speaks the real stream protocol: `HelloRequest`, `NewRequest`, `AttachRequest`, `SNAPSHOT_START`/`SNAPSHOT` adopted through `SnapshotTransfer`, `CREDIT` acks per frame, input `DATA` frames, `KillRequest`, `ListRequest`. Modes: latency, throughput, ceiling, attach, many1, many8, hubidle, inthru, keyrate. It takes `--host` and `--cert` so it can run on another machine. |
| `spikes/terminal-via-hub/blaster.py`, `sink.py` | A synthetic upstream that sends frames as fast as read; a program that reads raw stdin, hashes it and reports progress. |
| `spikes/terminal-via-hub/realdisplay.py` | Starts the private stack, an Xvfb display and a real `luxd-display` with `LUX_PTY_SOCKET` set to the relay (leg `relay`) or the daemon (leg `direct`). Creates a session, shows a terminal scene through the Hub, types with `xdotool` on that display only, takes screenshots, records `ss` evidence of who is connected to which socket, and with `--restart` restarts the Hub mid-stream. |
| `spikes/terminal-via-hub/run_buf.py`, `summarize_buf.py` | Three stacks side by side (relay buffer default, 16 KiB, 4 KiB); each repetition runs the four legs once in rotating order. |
| `spikes/terminal-via-hub/tick_probe.py`, `run_tick.py` | Runs luxd-pty with a different `select` timeout in `PtyServer.tick`, patched in the process only, and measures the quiet round trip. |
| `spikes/terminal-via-hub/run_all.py`, `summarize.py` | Interleaved driver (each repetition rotates which leg goes first) and the table generator. |

Design choice: the relay is a byte pipe. It does not parse the stream protocol.
Frames, credit windows, snapshots and acks pass through unchanged, so the daemon
and the Display needed no changes for the relay. The Display leg was tested with
a headless viewer for the measurements and with the real Display for the
screenshots and the restart test (sections 8 and 9); the real Display needs only
its `LUX_PTY_SOCKET` pointed at the relay socket.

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
  per run; an echo not seen within 2 s counts as absorbed. Four legs, runs
  interleaved with a rotating start: direct, Hub Unix with the default relay
  buffers (256 KiB), 16 KiB (`LUX_SPIKE_RELAY_BUF=16384`) and 4 KiB. Runs per leg:
  2, 2, 3 and 3 (the planned 12 per leg were stopped at 10 runs in total, about 15
  minutes each). Load average 3.1 to 4.0 (median 3.5), under `nice -n 5`.
  Only about 13 percent of probes were echoed as `DATA` (the daemon's snapshot
  resets absorb the rest, on every leg), so each run has about 60 latency
  samples and the p99 figures are weak.

| Leg | runs | echoed probes | p50 ms | p95 ms median (range) | p99 ms median | added p95 vs same-repetition direct, median (range) |
|-----|------|---------------|--------|-----------------------|---------------|------------------------------------------------------|
| direct | 2 | 135 of 1000 | 13.9 | 16.6 (16.2 to 17.0) | 21.8 | n/a |
| Hub, Unix, default buffers | 2 | 130 of 1000 | 13.7 | 17.0 (16.0 to 18.1) | 23.2 | +0.4 (-1.0 to +1.9) |
| Hub, Unix, 16 KiB | 3 | 182 of 1500 | 13.6 | 15.8 (15.5 to 16.3) | 16.4 | -0.9 (-1.5 to -0.4) |
| Hub, Unix, 4 KiB | 3 | 176 of 1500 | 14.1 | 15.9 (15.2 to 18.2) | 26.9 | +0.4 (-1.2 to +2.0) |

Verdict: pass the 5 ms line at every buffer size. The added p95 is within noise
and at most +2.0 ms in any single repetition. The evidence is 2 or 3 runs per leg
with about 60 samples each, which is enough to exclude the +11 ms seen in an
earlier 4-run comparison, not to rank the buffer sizes against each other. The
TLS leg was not rerun in this comparison. What it costs in throughput to use the
small buffers was not measured: the relay-ceiling run for 16 KiB and 4 KiB failed
(the synthetic upstream closed the connection), so the ceiling in 2b is for the
default buffers only.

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
per second" measures the Python viewer, not the transport.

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
no growth trend.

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
intact. Loopback used a self-signed certificate and no client authentication.
Section 11 has the run across two hosts.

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

### 8. A real Display through the relay

- Expected: works unchanged, since the Display dials `LUX_PTY_SOCKET`.
- Method: private stack (luxd-pty, luxd-hub with relay) plus Xvfb (1280x800) and
  a real `luxd-display` with `LUX_PTY_SOCKET` set to the relay's Unix socket and
  `DISPLAY` set to that Xvfb. A session was created, a terminal scene shown
  through the Hub, the terminal clicked and
  `echo via-relay-$((6*7)); seq 1 5` typed with `xdotool` on that display only.
- Result: the output appears in the terminal frame.
  Screenshots: `spikes/terminal-via-hub/results/real-display/relay-1-before.png` (prompt) and
  `spikes/terminal-via-hub/results/real-display/relay-2-after-command.png` (command, `via-relay-42`, and `1` to `5`).
  Both frames on screen (the scene's frame and the frame luxd-pty registers for
  the session) show the same shell through the relay.
- Evidence the direct socket was unused: `ss -xpn` listed three connections on
  the private sockets: the relay socket with `luxd-display` as its client; the
  daemon socket with `luxd-hub` (the relay's upstream) as a client; and the
  daemon socket with one Python child of luxd-pty (the terminal menu helper). No
  connection from `luxd-display` to the daemon socket existed. In the
  direct-leg run, `luxd-display` is the daemon socket's client. The relay's
  byte counters rose while typing: Display to daemon 413 to 1172 bytes, daemon
  to Display 4968 to 5437 bytes (`spikes/terminal-via-hub/results/real-display/relay-basic.jsonl`).

Verdict: pass. The success criterion is met on one host.

### 9. Hub restart mid-stream, real Display

- Method: as section 8, with the terminal running
  `while :; do n=$((n+1)); echo tick $n; sleep 1; done`. The Hub is killed
  (SIGKILL) and started again. "Hold" is how long the Hub stays down before the
  new one starts: 0 s (restart as fast as possible) and 3 s. Screenshots were
  taken every 0.09 s of the terminal area and the number of bright pixels used
  to see when it is blank, a banner, or a live terminal. Times are seconds after
  the kill. One run per leg and hold; load 3.5 to 7.5. Series and events:
  `spikes/terminal-via-hub/results/real-display/*-restart-hold*.jsonl`.

| Event | Relay, hold 0 | Direct, hold 0 | Relay, hold 3 | Direct, hold 3 |
|-------|---------------|----------------|---------------|----------------|
| New Hub is up | 1.05 | 1.67 | 4.1 | 4.4 |
| Terminal output updates | stops at 0.1 | continues | stops at 0.2 | continues |
| Terminal shows | banner until 1.7 | live | banner until 5.1 | live |
| Terminal live again | not before frames dropped | never stopped | 5.2 (1.1 s after the Hub is up) | never stopped |
| All frames removed (idle logo) | 1.7 | 3.4 | 6.3 | 6.4 |
| Terminal frame back | 5.9 | 7.5 | 10.6 | 10.7 |
| Frame back, seconds after the Hub is up | 4.8 | 5.8 | 6.5 | 6.3 |

Screenshots with the Hub down:
`spikes/terminal-via-hub/results/real-display/relay-hold0-4-hub-down.png` and `spikes/terminal-via-hub/results/real-display/relay-hold3-4-hub-down.png` show both
frames reading `Terminal <session>: disconnected: .../r.sock: [Errno 111]`
(connection refused). `spikes/terminal-via-hub/results/real-display/direct-hold0-4-hub-down.png` shows the same
frames live, with the keystrokes typed during the outage already in the shell.
After the restart: `spikes/terminal-via-hub/results/real-display/relay-hold0-6-final.png` and
`spikes/terminal-via-hub/results/real-display/direct-hold0-6-final.png`.

What survived, on both legs: the session, its scrollback (the earlier commands
and ticks are on screen) and the running program. What did not, on both legs:
the scene the client had shown (the new Hub has none: `GET /scenes` after the
restart lists only luxd-pty's own frame), and for some seconds all frames. The
frame luxd-pty registers returns by itself 4.8 to 6.5 s after the Hub is up on
both legs; that time is luxd-pty's reconnect to the new Hub, not the relay.

What differs because of the relay:

- Output stops for the time the Hub is down, and the terminal shows the
  disconnected banner. With a 3 s hold the Display's terminal link reconnected
  1.1 s after the Hub was up (the 1 s redial).
- Input typed during the outage is lost on the relay leg (`OUTAGE1` is absent
  from `spikes/terminal-via-hub/results/real-display/relay-hold0-6-final.png`) and delivered on the direct leg
  (`OUTAGE1tick 8` in `spikes/terminal-via-hub/results/real-display/direct-hold0-6-final.png`).
- On the relay leg with hold 0 the frames were removed 1.7 s after the kill,
  before the terminal link had redialed, so the user sees the banner and then
  the idle logo; with a 3 s hold the terminal was live again for 1.1 s before the
  frames were removed.

Verdict: a Hub restart through the relay costs the user live output and input
for the duration of the restart (1 to 4 s here); on the direct socket it costs
nothing for the terminal bytes, but the frames still disappear for about 4 s
(removed 0.7 to 2 s after the Hub is up, back 6 s after it is up). Nothing is
lost permanently on either leg.

### 10. Where the fixed 7.4 ms quiet round trip comes from

The daemon's main loop (`src/punt_lux/pty/server.py:62-66`):

```python
def tick(self, timeout: float = 0.005) -> bool:
    ...
    ready, writable, _ = select.select(
        [listener, *self._clients.readers], self._clients.writers, [], timeout
    )
    ...
    self._dispatch.pump()
```

The `select` waits only on the listener and the client sockets. The PTY master
descriptors are not in the set, so output the program produces after a
keystroke (cat's echo) is read by `pump()` only after `select` returns:
at the next client event or when the 5 ms timeout expires. When keystrokes
arrive every 2 ms or faster, each one wakes `select` and the echo is read
sooner, which is why the round trip falls to 3.4 ms at 500 keys per second.
`PtyHolder.pump` adds a 2 ms read budget (`holder.py:48`, `:98`).

Measurement: luxd-pty run with the timeout changed in-process
(`spikes/terminal-via-hub/tick_probe.py`), 1000 quiet keystrokes per run, 3 runs
per setting, interleaved, direct socket, load about 6:

| `select` timeout | p50 ms (3 runs) | p95 ms |
|------------------|-----------------|--------|
| 5 ms (as shipped) | 7.41, 7.42, 7.38 | 7.49 to 8.17 |
| 0.5 ms | 2.85, 2.85, 2.82 | 2.94 to 2.97 |
| 0.1 ms | 2.45, 2.45, 2.45 | 2.74 to 2.85 |

To remove it: put the PTY master descriptors of the live sessions in the
`select` read set (so output wakes the loop) instead of polling them on a
timeout, and keep a timeout only for housekeeping. A shorter timeout is the
cheap version and costs wake-ups while idle (the loop already wakes 200 times a
second). The source was not changed. The remaining 2.5 ms is the Python
viewer, the two socket hops and the 2 ms pump budget.

### 11. Two hosts

Two machines on the same home network: `okinos` (24 cores, load 2 to 6) ran the
spike build's luxd-pty and luxd-hub from a private clone and a private state
directory; `pembroke` (8 cores, load 3 to 5) ran the viewer.

#### 11a. Second machine, single host

The same harness on okinos alone, as a second single-host data point on a quiet
machine. Interleaved; 4 runs per leg quiet, 3 per leg at each key rate, 4 to 5
per leg under flood (about 147 echoed probes of 500 per run).

| Keystroke round trip on okinos | direct | Hub, Unix | Hub, TLS |
|--------------------------------|--------|-----------|----------|
| Quiet, p50 / p95 ms | 7.25 / 7.29 | 7.28 / 7.68 | 7.30 / 7.60 |
| 100 keys per second, p50 / p95 ms | 7.26 / 7.31 | 7.21 / 7.38 | 7.33 / 7.47 |
| 1000 keys per second, p50 / p95 ms | 3.10 / 4.12 | 3.16 / 4.11 | 3.18 / 4.14 |
| Under output flood, p50 / p95 ms | 16.29 / 18.40 | 16.72 / 18.93 | 16.44 / 18.34 |

Verdict: added p95 is 0.4 ms quiet and at most 0.5 ms under flood. Both pass
lines hold on a second machine. The raw files are on okinos under
`~/spike-pty-hub/lux/spikes/terminal-via-hub/results/okinos-local/`.

#### 11b. Viewer on one host, daemon and Hub on the other

- Method: 2000 quiet keystrokes per run, 6 runs per leg, interleaved. All three
  legs cross the same network link through one ssh connection: the daemon's
  socket (direct), the relay's Unix socket, and the relay's TLS port. The relay
  port was not opened on the network, because the spike relay has no
  authentication; so this measures the Hub hop across a network, not the Hub's
  TLS listener exposed to it.
- The link: a 100-packet ping during the runs measured 3.8 ms minimum, 34 ms
  average, 230 ms maximum, 3 percent loss.

| Leg | p50 ms | p95 ms | p99 ms | Keystrokes lost |
|-----|--------|--------|--------|-----------------|
| direct | 19.8 | 124.5 | 232.2 | 0 |
| Hub, Unix | 19.8 | 125.3 | 241.8 | 0 |
| Hub, TLS | 20.4 | 138.6 | 248.7 | 0 |

Verdict: across a network the link sets the latency and the Hub hop is not
visible in it (p50 +0.0 ms Unix, +0.6 ms TLS). Raw files:
`spikes/terminal-via-hub/results/two-host/`.

Not measured across hosts: the key-rate sweep (a third of its runs reported
negative latencies, a fault in the harness's echo matching at this round-trip
time; the files are kept and the numbers are not used), keystroke latency under
flood (the probe timed out), and attach (the harness failed with `EINVAL`).

## Pass lines

| Line | Result |
|------|--------|
| Added keystroke p95 at most 2 ms, quiet | Pass: within noise, p50 +0.15 ms |
| Added keystroke p95 at most 5 ms, under flood | Pass at default, 16 KiB and 4 KiB relay buffers: median added p95 +0.4, -0.9, +0.4 ms; worst single repetition +2.0 ms; 2 or 3 runs per leg |
| Throughput via Hub at least half of direct | Pass for the real daemon (ratio 1.0, limited by the daemon and the viewer, not the transport). Raw relay ceiling: Unix 0.82 passes; TLS 0.32 fails the line, at 591 MB/s against the 14 MB/s a real terminal produces. Small-buffer throughput not measured |
| No unrelated Hub operation p95 above 50 ms during a flood | Pass: 6.6 ms (1 terminal), 6.5 ms (8 terminals) |
| No unbounded Hub memory growth | Pass for what was run: relay buffers capped at 848 KiB, RSS flat over hours; no long soak |
| A real Display shows a shell through the relay | Pass (section 8) |
| Hub restart loses no session | Pass: session, scrollback and program survive; typed input during the outage is lost (section 9) |

## What breaks or needs a decision

1. Back-pressure across two legs. The credit window is end to end (the relay
   never parses frames), so the daemon still stops sending when the viewer stops
   acking. The Hub holds at most two write buffers and one read buffer per
   connection: 848 KiB was the largest seen with 256 KiB limits. Shrinking the
   limits to 16 KiB or 4 KiB made no difference to keystroke latency under flood
   (section 1b); its throughput cost was not measured.
2. Hub restart. The relay's connections close with the Hub: the terminal stops,
   a banner shows, input typed meanwhile is lost, and the Display redials after
   1 s. The direct socket has none of that today. A framed relay could buffer
   input across the gap; the byte pipe cannot.
3. The frame luxd-pty registers returns 4.8 to 6.5 s after a Hub restart on both
   paths, and the client's own scene is gone (the Hub holds scenes in memory).
   That is independent of this decision.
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

## Ruling

The operator ruled on 2026-12-24:

- Terminal bytes go through the Hub.
- A Hub restart is not a concern: the shells persist in the terminal daemon.
- Authentication of the network leg is required in any case and is tracked as
  the mutual TLS work.

## Recommendation at the time of the spike

Route terminal bytes through the Hub, and drop the direct socket for the Display
once the Hub's network leg authenticates its peer (mutual TLS). Until then the
direct socket, with its same-user check, stays.
The hop costs about 0.2 ms per keystroke and nothing visible in throughput,
attach or Hub responsiveness; a TLS leg costs about 0.3 ms more and 15 MB/s of
real-terminal throughput is unaffected. It is the only design that works when
the Display is on another host, and keeping the direct socket as well buys no
measurable benefit.

Separately, fix the paste-over-1-MiB break; it does not depend on this decision.
A Hub restart costs the terminal a few seconds of output and input (section 9);
decide whether that is acceptable, or whether the relay should buffer input
across a Hub restart. The 7.4 ms quiet round trip is the daemon's, not the
Hub's, and is removable on its own (section 10).

If the operator rules for the Hub path, build the relay as a framed one rather
than the spike's byte pipe only if per-session authorization is wanted; for
latency and throughput the byte pipe is sufficient.
