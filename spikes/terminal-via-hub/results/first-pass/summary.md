# Summary of results (medians over interleaved reps)

### 1a. Keystroke round trip, quiet (2000 keystrokes per run)

| leg | runs | failed | p50 ms | p95 ms | p99 ms | p95 range | load1 range |
|---|---|---|---|---|---|---|---|
| direct | 0 | 0/0 | - | - | - | - | - |
| unix | 0 | 0/0 | - | - | - | - | - |
| tls | 0 | 0/0 | - | - | - | - | - |

### 1b. Keystroke round trip while the program floods output

| leg | runs | failed | p50 ms | p95 ms | p99 ms | p95 range | load1 range |
|---|---|---|---|---|---|---|---|
| direct | 0 | 4/4 | - | - | - | - | 7.4-10.8 |
| unix | 0 | 4/4 | - | - | - | - | 8.0-9.7 |
| tls | 0 | 4/4 | - | - | - | - | 8.8-10.8 |

### 2. Output throughput, 200 MB flood (real daemon)

| leg | runs | failed | seconds to marker | MB delivered of ~210 | MB/s delivered | snapshot resets | drain ms | load1 range |
|---|---|---|---|---|---|---|---|---|
| direct | 8 | 1/9 | 8.54 | 139.86 | 14.73 | 16.00 | 8.18 | 6.3-29.4 |
| unix | 9 | 0/9 | 9.26 | 131.22 | 13.85 | 18.00 | 8.57 | 6.1-29.8 |
| tls | 8 | 0/8 | 5.85 | 92.33 | 14.92 | 27.00 | 8.16 | 6.3-29.6 |

### 2b. Relay ceiling, 2000 MB from a synthetic upstream

| leg | runs | failed | MB/s | viewer CPU s | Hub CPU s | Hub max buffered KiB | load1 range |
|---|---|---|---|---|---|---|---|
| direct | 0 | 0/0 | - | - | - | - | - |
| unix | 0 | 0/0 | - | - | - | - | - |
| tls | 0 | 0/0 | - | - | - | - | - |

### 3. Attach to adopted snapshot (30 attaches per run)

| screen | leg | runs | failed | p50 ms | p95 ms | snapshot KiB | load1 range |
|---|---|---|---|---|---|---|---|
| empty | direct | 0 | 0/0 | - | - | - | - |
| empty | unix | 0 | 0/0 | - | - | - | - |
| empty | tls | 0 | 0/0 | - | - | - | - |
| 10,000 lines | direct | 0 | 0/0 | - | - | - | - |
| 10,000 lines | unix | 0 | 0/0 | - | - | - | - |
| 10,000 lines | tls | 0 | 0/0 | - | - | - | - |

### 4 and 5. Cost to the Hub (unrelated REST operations while terminals flood)

| scenario | leg | runs | failed | show p50 | show p95 | ping p50 | ping p95 | Hub CPU % | Hub RSS growth MB | flood MB/s | echo p95 ms | load1 range |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 terminal flood | direct | 4 | 0/4 | 9.07 | 26.50 | 2.42 | 7.58 | 24.33 | 0.01 | 19.26 | 59.96 | 6.6-13.3 |
| 1 terminal flood | unix | 4 | 0/4 | 11.62 | 30.28 | 3.09 | 10.30 | 31.41 | 0.00 | 19.97 | 224.36 | 8.9-12.4 |
| 8 terminals flood | direct | 3 | 0/3 | 8.85 | 19.44 | 2.43 | 6.94 | 26.54 | 0.11 | 2.96 | 49.95 | 8.7-14.2 |
| 8 terminals flood | unix | 3 | 0/3 | 7.93 | 18.86 | 2.26 | 5.47 | 27.92 | 0.12 | 3.26 | 112.58 | 10.2-13.1 |

### 7a. Input paste (hash checked at both ends)

| case | leg | runs | intact | sink MB/s | seconds | failures | load1 range |
|---|---|---|---|---|---|---|---|

### 7b. Keystroke rate (20 s per run)

| sent/s | leg | runs | delivered/s | in order | bytes lost | p50 ms | p95 ms | p99 ms | load1 range |
|---|---|---|---|---|---|---|---|---|---|
