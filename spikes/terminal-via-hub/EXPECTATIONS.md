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
