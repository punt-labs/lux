# Expected results, written before the measured runs

(One 200-keystroke smoke run on each of direct and unix, load about 9 to 10,
was done earlier to prove the harness works. It showed p50 8.1 ms on both. Those
numbers are not used; the measured runs are in `results/`.)

Pass lines proposed in the contract: added keystroke p95 <= 2 ms quiet and
<= 5 ms under flood; Hub throughput >= half of direct; no unrelated Hub
operation p95 above 50 ms during a flood; no unbounded Hub memory growth.

| # | Measurement | Expectation before running |
|---|-------------|----------------------------|
| 1a | Keystroke round trip, quiet | Dominated by the daemon's own cadence (about 8 ms in the smoke run). The relay adds one local hop, so added p95 is under 1 ms on an idle machine. Load 10 to 20 will add noise of several ms; interleaving is what makes the delta readable. Pass. |
| 1b | Keystroke round trip, under flood | Echo queues behind flood bytes in the credit window (256 KiB) and, via the Hub, in two more write buffers (256 KiB high-water each). Added p95 is a few ms to tens of ms. I expect the 5 ms line to be at risk. |
| 2 | Throughput, 200 MB flood | Direct is bounded by the viewer and the daemon's terminal emulator in Python. The relay is a plain copy loop and should not be the bottleneck. Expect via-Hub at 70 to 100 percent of direct. Pass the half line. |
| 3 | Attach, empty and 10,000-line history | The snapshot is the same bytes. Added time is one hop per frame: under 2 ms empty, under 10 percent with history. |
| 4 | Hub cost during one flood | The relay shares the Hub's event loop and GIL with the REST threads. Expect scene-show and ping p95 to rise from a few ms idle to 10 to 40 ms during the flood. Hub CPU 30 to 70 percent of one core. RSS growth under 30 MB. Pass the 50 ms line, with little margin. |
| 5 | Eight terminals flooding | One event loop copies all eight streams. Expect Hub CPU near one full core, aggregate throughput capped by that core, unrelated Hub p95 above 50 ms. I expect this to FAIL the 50 ms line. Keystroke latency worse than in 1b. |
| 6 | TLS over loopback TCP | TLS encryption in Python's ssl adds CPU per byte: throughput 50 to 80 percent of the Unix relay leg, still above half of direct only if direct is the slower side. Keystroke latency +0.3 ms over the Unix relay. |
| bound | Memory bound under back-pressure | Credit windows are end to end (the relay never parses frames), so the Hub holds at most the two write-buffer high-water marks plus the 256 KiB read limit per connection. Expect max_buffered under about 1 MiB. |

## Added after the first throughput trial (written before the full runs)

The trial (`results/trial-throughput.jsonl`, load 25 to 30) showed that the
daemon does not forward every byte: when the viewer lags it sends a snapshot
reset and skips output (89 to 175 MB of 200 MB arrived, 8 to 28 resets). So
"bytes per second delivered" mixes relay speed with daemon coalescing. Two
changes: (a) report completion time, bytes delivered and resets together;
(b) add 2b, a relay ceiling with a synthetic upstream that has no emulator.

| # | Measurement | Expectation before running |
|---|-------------|----------------------------|
| 2b | Relay ceiling, 1000 MB from a synthetic upstream, no frame decode in the viewer | Direct Unix: 1 to 3 GB/s. Hub Unix leg: 150 to 400 MB/s (asyncio copy in one Python thread, one read and one write per 256 KiB). Hub TLS leg: 80 to 200 MB/s. Hub CPU near 100 percent of one core on the relay legs. Hub memory bounded at the two write-buffer limits plus the 256 KiB read limit (max_buffered under 1 MiB). |
| 7a | Input paste, 1 MB (all at once) and 10 MB (512 KB window) into a raw-stdin program | The daemon's input queue holds 1 MiB and raises when it overflows, so a 1 MB burst fits and a 10 MB burst does not (it will break the connection, on every leg, because the relay does not parse input). Windowed 10 MB should arrive intact, hash equal on both ends. Rate limited by the pty and the daemon's pump (tens of MB/s at most); the Hub leg adds under 10 percent. No bytes lost or reordered. |
| 7b | Keystroke rate 30, 100, 500, 1000 per second for 20 s | Delivered rate equals sent rate at 30 and 100 on all legs. The daemon's cadence (about 8 ms per round) bounds batch latency, not rate; latency stays near the single-keystroke figure until the viewer or daemon falls behind. Expect latency to climb first at 1000 per second (Python viewer and load), on all three legs, with the Hub legs climbing slightly earlier. No byte lost or reordered. |
