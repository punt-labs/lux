# Local Signer and Key Directory: observed results

Provenance: PL-2605, supplied `spike3-evidence.md`, measured functional
outcomes and incomplete-run notes. Run date not recorded.

**Partial proof.** The lab used a source-built Buzz CLI and local relay,
Buzz SDK owner attestations, Buzz and Biff recipient checks, and the Biff
directory library over Ethos. The signer was a lab stand-in for part of
the Buzz local credential provider protocol, not a Lux component or Buzz
Desktop. No Lux code ran.

## Last complete run

| Observation | Result |
|-------------|--------|
| Sends attempted by two agents with different owners | 50 |
| Messages accepted and read back | 47/50 |
| Read-back messages attributed to the correct owner | 47/47 |
| Command-line send time, median / p95 | 18.9 / 29.6 ms |
| Signing time across 200 requests, median / p95 | 0.86 / 1.0 ms |
| Temporary signing access | Worked before expiry or withdrawal; refused afterward. |
| Relay admission after owner membership removal | Refused new sends; earlier accepted messages still verified. |

## Incomplete and failed runs

- Three of 50 sends in the last complete run did not complete because the
  local client could not confirm the signer before sending. The previous
  complete run had one such failure in 50 attempts. The cause was not
  determined.
- An earlier separate-account arrangement was not accepted by the client
  and sent 0/50. Other attempts stopped on setup errors; an interrupted
  repeated-send measurement produced no result.

## Limits

The supported same-account setup did not establish isolation of long-term
agent keys from callers. A directory lookup did not establish owner trust;
the recipient already trusted the owner identities. A valid attestation
alone did not establish recipient-side expiry and withdrawal policy.
The lab used one Linux machine and one local relay for short, small runs.
It did not test remote hosts, macOS, restarts, or load.
