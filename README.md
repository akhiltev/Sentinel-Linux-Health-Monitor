# Sentinel

Predictive health monitoring for **Linux and Windows**. Sentinel samples system telemetry, projects *when* a resource will hit a critical level, finds the process behind the trend, and offers to close it, but only after you confirm.

## Run

```
pip install -r requirements.txt
python -m sentinel                # dashboard at http://127.0.0.1:8765
python -m sentinel --dry-run      # nothing is ever terminated; actions are only logged
python -m sentinel --cli          # terminal report, no dashboard
python -m unittest discover -s tests -t .
```

Linux users: see [README_LINUX.md](README_LINUX.md) for setup, the launcher script and systemd.`n`nPredictions appear after about 10 samples (20 s at the default interval).

## What it does

| Feature | How |
|---|---|
| Time-to-crash | Linear regression over the last 10 min per metric, with a **range** (90% interval) and confidence from RÂ². Reports `stable`, `unpredictable` or `insufficient data` instead of guessing. Flags when a trend is levelling off. |
| Metrics | Available memory, swap, CPU temperature, disk free, CPU load |
| Sustained offenders | CPU at or above 80% of a core for 30 s, or RSS growing 20 MB/min or more (fit with RÂ² of 0.7 or more). It looks for the runaway pattern. A tool outside the process cannot see inside a loop. |
| What-if | "Closing it frees ~1.5 GB; memory exhaustion moves from ~8 min to ~40 min" |
| Chrome / Edge | Always names the process type. Start the browser with `--remote-debugging-port=9222 --user-data-dir=<separate folder>` (Chrome 136+ ignores the port flag on the default profile) to list real tabs and close **one tab** only. Without that flag, terminating a renderer closes every tab it hosts. |
| Terminate | Confirmation dialog, graceful first, force-kill only on a second confirmation |

## Safety (enforced server-side)

- Protected list of OS and shell processes. Sentinel and its parent chain are protected too.
- Only processes owned by the current user.
- PID plus start time must match, so a reused PID is never killed.
- Server binds to `127.0.0.1`, checks the Host header, and needs a per-run token on every action.
- Every attempt, including refusals and dry runs, is written to `data/audit.jsonl`.

## Platform notes

- **Windows:** temperature comes from the ACPI thermal-zone counter (no admin needed). It is coarse (1 K steps) and some machines expose no CPU zone.
- **Linux:** temperature comes from `psutil.sensors_temperatures()` (shows n/a in VMs/containers). SMART disk attributes are **not** in the MVP. Verified on Linux (WSL2 kernel in a Docker container): all 25 tests, live leak and CPU detection, and the shell scripts.`n- **Root:** Sentinel refuses to run as root/Administrator unless you pass `--allow-root`.`n- **Linux helpers:** `scripts/sentinel.sh` (launcher, creates a virtualenv, skips the browser on headless boxes), `scripts/trend.sh` (awk trend report from `data/metrics.csv`), `scripts/sentinel.service` (systemd user unit).
- Process scanning is costly on Windows (about 2 s for 380 processes), so it runs on an adaptive duty cycle. Measured overhead is about 20% of one core.

## Demo

```
python -m sentinel --dry-run
python tools/stress.py both --mb-per-s 10 --max-mb 1500   # separate terminal; memory is capped
```

## Not in the MVP

SMART trends, remote or server-side termination (designed as a future `--remote user@host` mode over SSH with the same confirmation flow), and auto-start as a service.


