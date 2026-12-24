# Summary of results (medians over interleaved reps)

### 1a. Keystroke round trip, quiet (2000 keystrokes per run)

| leg | runs | failed | p50 ms | p95 ms | p99 ms | p95 range | load1 range |
|---|---|---|---|---|---|---|---|
| direct | 5 | 0/5 | 7.45 | 8.57 | 13.83 | 7.7-12.2 | 5.1-15.9 |
| unix | 5 | 0/5 | 7.60 | 8.23 | 9.76 | 7.8-13.3 | 5.4-17.2 |
| tls | 4 | 0/4 | 7.71 | 7.98 | 8.88 | 7.9-11.5 | 5.5-7.8 |

### 1b. Keystroke round trip while the program floods output

| leg | runs | failed | p50 ms | p95 ms | p99 ms | p95 range | load1 range |
|---|---|---|---|---|---|---|---|
| direct | 4 | 0/4 | 14.41 | 19.26 | 52.56 | 17.7-43.0 | 3.7-6.4 |
| unix | 4 | 0/4 | 14.50 | 30.36 | 48.52 | 17.8-70.6 | 4.2-7.1 |
| tls | 4 | 0/4 | 14.41 | 22.26 | 68.49 | 18.0-30.6 | 3.3-4.6 |

### 2. Output throughput, 200 MB flood (real daemon)

| leg | runs | failed | seconds to marker | MB delivered of ~210 | MB/s delivered | snapshot resets | drain ms | load1 range |
|---|---|---|---|---|---|---|---|---|
| direct | 4 | 0/4 | 1.43 | 19.86 | 14.04 | 42.00 | 9.12 | 3.2-3.3 |
| unix | 4 | 0/4 | 1.43 | 21.42 | 14.82 | 42.00 | 7.41 | 3.1-3.4 |
| tls | 4 | 0/4 | 1.42 | 21.37 | 15.12 | 42.00 | 8.54 | 3.1-3.4 |

### 2b. Relay ceiling, 2000 MB from a synthetic upstream

| leg | runs | failed | MB/s | viewer CPU s | Hub CPU s | Hub max buffered KiB | load1 range |
|---|---|---|---|---|---|---|---|
| direct | 4 | 0/4 | 1874.04 | 0.91 | 0.00 | 828.58 | 9.8-10.3 |
| unix | 4 | 0/4 | 1534.95 | 0.95 | 1.15 | 828.58 | 9.6-11.0 |
| tls | 4 | 0/4 | 591.46 | 3.48 | 2.49 | 828.58 | 9.4-10.5 |

### 3. Attach to adopted snapshot (30 attaches per run)

| screen | leg | runs | failed | p50 ms | p95 ms | snapshot KiB | load1 range |
|---|---|---|---|---|---|---|---|
| empty | direct | 4 | 0/4 | 0.60 | 0.80 | 1.13 | 6.5-7.5 |
| empty | unix | 4 | 0/4 | 0.78 | 1.17 | 1.13 | 6.5-7.3 |
| empty | tls | 4 | 0/4 | 1.07 | 1.94 | 1.13 | 6.6-7.3 |
| 10,000 lines | direct | 4 | 0/4 | 1.38 | 2.55 | 6.29 | 7.3-7.6 |
| 10,000 lines | unix | 4 | 0/4 | 1.44 | 3.82 | 6.29 | 7.3-8.0 |
| 10,000 lines | tls | 4 | 0/4 | 1.88 | 3.68 | 6.43 | 7.3-8.3 |

### 4 and 5. Cost to the Hub (unrelated REST operations while terminals flood)

| scenario | leg | runs | failed | show p50 | show p95 | ping p50 | ping p95 | Hub CPU % | Hub RSS growth MB | flood MB/s | echo p95 ms | load1 range |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| idle | direct | 4 | 0/4 | 7.54 | 14.79 | 2.06 | 5.18 | 25.88 | 0.09 | - | - | 7.0-10.4 |
| idle | unix | 4 | 0/4 | 6.44 | 12.98 | 1.74 | 3.56 | 24.75 | 0.11 | - | - | 7.8-9.1 |
| 1 terminal flood | direct | 4 | 0/4 | 5.46 | 6.36 | 1.35 | 1.78 | 23.52 | 0.14 | 18.86 | 14.58 | 3.4-4.2 |
| 1 terminal flood | unix | 4 | 0/4 | 5.63 | 6.58 | 1.38 | 1.86 | 27.94 | 0.14 | 18.97 | 13.92 | 3.0-3.7 |
| 8 terminals flood | direct | 3 | 0/3 | 5.41 | 6.39 | 1.35 | 1.79 | 23.61 | 0.18 | 2.61 | 862.50 | 3.6-4.1 |
| 8 terminals flood | unix | 3 | 0/3 | 5.48 | 6.50 | 1.37 | 1.85 | 24.68 | 0.15 | 2.73 | 501.98 | 3.3-4.3 |

### 7a. Input paste (hash checked at both ends)

| case | leg | runs | intact | sink MB/s | seconds | failures | load1 range |
|---|---|---|---|---|---|---|---|
| input_1mb | direct | 4 | 4 | 2.84 | 0.36 | - | 5.7-6.3 |
| input_1mb | unix | 4 | 4 | 2.74 | 0.37 | - | 5.7-6.3 |
| input_1mb | tls | 4 | 4 | 2.64 | 0.39 | - | 5.7-6.0 |
| input_10mb | direct | 4 | 4 | 2.73 | 3.70 | - | 5.9-7.9 |
| input_10mb | unix | 4 | 4 | 2.66 | 3.77 | - | 6.0-7.9 |
| input_10mb | tls | 4 | 4 | 2.52 | 3.99 | - | 6.0-7.6 |
| input_burst1 | direct | 3 | 3 | 2.73 | 0.37 | - | 7.5-7.6 |
| input_burst1 | unix | 3 | 3 | 2.80 | 0.37 | - | 7.4-7.7 |
| input_burst1 | tls | 3 | 3 | 2.66 | 0.39 | - | 7.4-7.5 |
| input_burst10 | direct | 3 | 0 | - | - | BrokenPipeError: [Errno 32] Broken pipe; ConnectionResetError: [Errno 104] Connection reset | 7.5-7.7 |
| input_burst10 | unix | 3 | 0 | - | - | BrokenPipeError: [Errno 32] Broken pipe | 7.5-7.7 |
| input_burst10 | tls | 3 | 0 | - | - | ConnectionResetError: [Errno 104] Connection reset | 7.7-7.7 |

### 7b. Keystroke rate (20 s per run)

| sent/s | leg | runs | delivered/s | in order | bytes lost | p50 ms | p95 ms | p99 ms | load1 range |
|---|---|---|---|---|---|---|---|---|---|
| 30 | direct | 3 | 30.04 | True | 0 | 7.49 | 7.73 | 7.87 | 3.5-9.7 |
| 30 | unix | 3 | 30.04 | True | 0 | 7.72 | 7.91 | 8.31 | 3.3-8.7 |
| 30 | tls | 3 | 30.04 | True | 0 | 7.91 | 8.18 | 8.49 | 3.5-7.5 |
| 100 | direct | 3 | 100.01 | True | 0 | 7.48 | 7.64 | 7.78 | 3.3-3.8 |
| 100 | unix | 3 | 100.01 | True | 0 | 7.60 | 7.79 | 7.91 | 3.4-4.1 |
| 100 | tls | 3 | 100.01 | True | 0 | 7.81 | 8.04 | 8.18 | 3.5-4.0 |
| 500 | direct | 3 | 499.98 | True | 0 | 3.31 | 4.42 | 4.68 | 3.9-4.3 |
| 500 | unix | 3 | 499.98 | True | 0 | 3.48 | 4.56 | 5.06 | 4.2-4.7 |
| 500 | tls | 3 | 499.98 | True | 0 | 3.66 | 4.78 | 5.24 | 4.0-4.7 |
| 1000 | direct | 3 | 999.84 | True | 0 | 3.36 | 4.41 | 4.64 | 3.8-5.0 |
| 1000 | unix | 3 | 999.83 | True | 0 | 3.61 | 5.18 | 7.00 | 3.4-6.1 |
| 1000 | tls | 3 | 999.85 | True | 0 | 3.75 | 5.22 | 7.50 | 4.2-6.1 |
