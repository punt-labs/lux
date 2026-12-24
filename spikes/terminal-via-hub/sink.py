"""SPIKE: the program on the far end of a terminal's stdin for input tests.

    python sink.py TOTAL_BYTES OUT_JSON
Reads raw bytes from stdin, hashes them, prints ``P<count>`` every 256 KiB so the
viewer can window its paste, and writes {bytes, sha256, t_first, t_last} when
TOTAL_BYTES have arrived (or on a 120 s stall), then prints SINKDONE.
"""

from __future__ import annotations

import hashlib
import json
import os
import select
import sys
import time

total, out = int(sys.argv[1]), sys.argv[2]
h = hashlib.sha256()
got, t_first, t_last, next_mark = 0, 0.0, 0.0, 256 * 1024
sys.stdout.write("SINK" "READY\n")
sys.stdout.flush()
idle = time.monotonic()
while got < total and time.monotonic() - idle < 120:
    if not select.select([0], [], [], 1.0)[0]:
        continue
    data = os.read(0, 1 << 20)
    if not data:
        break
    idle = time.monotonic()
    t_last = time.time()
    t_first = t_first or t_last
    h.update(data)
    got += len(data)
    if got >= next_mark:
        sys.stdout.write(f"P{got}\n")
        sys.stdout.flush()
        next_mark += 256 * 1024
with open(out, "w") as f:
    json.dump({"bytes": got, "sha256": h.hexdigest(), "t_first": t_first,
               "t_last": t_last}, f)  # fmt: skip
sys.stdout.write("SINK" "DONE\n")
sys.stdout.flush()
time.sleep(30)
