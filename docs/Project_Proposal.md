# A Project On

**Sentinel: A Predictive Health Monitoring, Failure-Timeline Estimation and Guided Remediation System for Linux and Windows Machines**

*For the partial fulfilment of the Course*
**Linux & Shell Programming (CSET-213)**
*Academic Year: 2025-26 (Odd Semester)*

**Submitted by**
Ansh Tewatia (25CSEU0782)
Shardul Agarwal (Enrolment No: `<To be filled>`)

**Under The Supervision of**
`<Faculty Name>`

School of Computer Science Engineering & Technology
Bennett University (The Times Group), Greater Noida, UP-201310, India
September 2026

---

## Contents

| Topic | Page No |
|---|---|
| Introduction | 2 |
| Project Scope | 2 |
| Addressed the Problem: Targeted Applications | 2 |
| Project Objectives | 3 |
| Novelty/Innovation in the existing work | 3 |
| Required Tools | 3 |
| Frontend Dashboard Design | 4 |
| Gantt Chart | 4 |
| Future Work | 5 |
| References | 5 |

---

## 1. Introduction

Modern machines expose a wealth of low-level telemetry: `/proc` and `/sys` on Linux, performance counters and thermal zones on Windows, plus SMART disk attributes. Most monitoring tools (Netdata, Glances, htop, Task Manager) show the current or recent state only: CPU load, memory, disk activity and temperature right now. They do not say where those metrics are heading, and they do not tie a trend to the specific process responsible. Failures such as out-of-memory (OOM) crashes, thermal shutdowns and a full disk are therefore usually noticed only after they happen, when unsaved work is already lost.

This project proposes **Sentinel**, a lightweight monitoring framework that samples key health indicators, fits a short-term trend to each one, and estimates **when each metric will reach a critical level if the current workload continues**. The estimate is a range with a confidence level, for example "available memory is critical in about 8 minutes (range 7 to 9 minutes, medium confidence)". Sentinel also identifies the process whose behaviour is driving the trend. It looks for the runaway pattern a stuck loop or memory leak produces: sustained CPU use or steadily growing memory. It then explains the reason, estimates how much closing it would help, and **asks the user for permission** before terminating it. Results are shown in the terminal and in a local web dashboard that draws each metric's history, its projected line and the critical threshold.

## 2. Project Scope

The MVP covers a single machine running Linux or Windows. It monitors five indicators: available memory, swap usage, CPU temperature, free disk space and CPU load. For each one it logs periodic readings, fits a rolling linear trend, and reports a time-to-threshold range, or states honestly that the metric is stable, too noisy to predict, or lacks data. A per-process tracker detects processes with sustained CPU use or growing memory and ranks them by their contribution to the trend. For Chromium-based browsers it identifies the process type and, when the browser is started with a remote-debugging port and a separate user-data directory, lists real tabs so a single tab can be closed. Termination is always user-confirmed, restricted by a protected-process list and user ownership, and recorded in an audit log. The project does not aim to be an enterprise monitoring suite: it excludes multi-node monitoring, authentication and cloud observability. Disk SMART trend analysis and remote (server-side) termination are listed as future work.

## 3. Addressed the Problem: Targeted Applications

Sudden, unexplained slowdowns and crashes are common frustrations for students, developers and administrators: a browser tab that leaks memory until the system freezes, a runaway script that keeps a core at 100% and heats a laptop, or a disk that fills during a long job. Existing tools show only a snapshot, or alert at a fixed threshold that has already been crossed. Two machines with the same reading can be in very different danger depending on whether the metric is stable or climbing quickly, and today's tools cannot tell the user which case they are in or which program is responsible.

Sentinel targets personal laptops, lab workstations and small self-managed servers used for development or long-running compute work. The user gets an early, explainable warning ("this process is using 1.4 GB more memory every minute and memory will run out in about 8 minutes"), a recommended action, and a one-click, confirmed way to act on it. This applies directly to student lab machines at Bennett University and to personal development environments where enterprise monitoring is impractical.

## 4. Project Objectives

1. Build a telemetry pipeline that samples at least five health indicators (memory, swap, CPU temperature, disk free, CPU load) together with per-process CPU and memory data at a configurable interval (default 2 s), on both Linux and Windows, keeping Sentinel's own overhead below 25% of one core on a machine with about 400 processes.
2. Implement a trajectory module (linear regression over a sliding 10-minute window) that gives a time-to-threshold range and confidence level for each indicator, reports "stable" or "unpredictable" when the data does not support a number, and detects sustained-CPU and memory-growth processes. Validate it on controlled workloads (synthetic leaks, CPU burners, noise, flat and recovering series) with at least 90% of critical trends flagged correctly and no false predictions on flat data.
3. Deliver a dashboard and report that names the likely cause, shows the history, projection and threshold on one chart, estimates the benefit of closing the process, and lets the user terminate that process (or one browser tab) after explicit confirmation, with a protected-process list, user-ownership check, dry-run mode and an audit log of every action.

## 5. Novelty/Innovation in the existing work

The novelty of Sentinel is the combination of (a) trend-based rather than threshold-based health prediction, (b) attribution of the trend to the specific process responsible, and (c) guided remediation with a quantified "what if I close it" estimate. Netdata, sar and Task Manager record history and show the current state, but they do not extrapolate when a resource will run out, and they do not attach that projection to a culprit. smartd alerts only after vendor thresholds are crossed. Sentinel also reports how sure it is: it gives a range and a confidence level, and says "stable" or "unpredictable" when the data does not justify a number, so users are not misled by false precision.

The prediction method is deliberately simple, explainable statistics instead of opaque machine learning, so a user can verify it, and it is framed as a directional estimate and not a guaranteed crash time. A tool outside a program cannot see its internal loops. Sentinel therefore detects the observable signature of a runaway loop or leak (sustained CPU use, steady memory growth) and says so plainly. Termination is never automatic: the action is user-confirmed, limited to the current user's non-protected processes, checked against PID reuse, and logged for audit. Browser tabs get special handling because one renderer can host several tabs: when remote debugging is enabled Sentinel can close a single tab and leave the rest alone.

## 6. Required Tools

- Python 3 with `psutil` (cross-platform process, memory, disk and sensor access); standard-library `http.server`, `unittest`, `json`
- Linux: `/proc` and `/sys` (read through psutil); Bash launcher (`sentinel.sh`), `awk` trend report (`trend.sh`) and a systemd user unit; `smartctl` is planned (see Future Work)
- Windows: PowerShell / CIM (`Win32_PerfFormattedData_Counters_ThermalZoneInformation`) for temperature
- Chrome DevTools HTTP endpoint (`/json/list`, `/json/close/<id>`) for per-tab listing and closing
- HTML5 / CSS3 / JavaScript with a Canvas chart (no external libraries, works offline)
- `stress`-style test generators (`tools/stress.py`) for CPU and memory-leak simulation
- Git for version control

## 7. Frontend Dashboard Design

The dashboard is a single-page application served locally at `http://127.0.0.1:8765`. The Python backend does all sampling and prediction; the page only displays it and relays confirmed user actions. It polls `/api/state` every 2 seconds and shows:

- **A headline banner** such as "At the current trend, available memory reaches a critical level in about 8 minutes (range 7 to 9 minutes, medium confidence). Main suspect: python.exe (PID 29312)."
- **Per-metric cards** with a colour-coded status (OK / Warning / Critical) and a chart of history (solid), projection (dashed) and critical threshold (red line, with a marker at the crossing point).
- **An offenders panel** listing each flagged process with a plain-language reason, the what-if estimate, per-tab Close buttons for browsers started with remote debugging, and a Terminate button.
- **A confirmation dialog** for every action, a second confirmation before any force-kill, and a greyed-out button with the reason for protected processes.
- **Top applications** (rolled up by app name) and an **action log** read from the audit file.

The page makes no decisions of its own. The server checks the same safety rules on every request, validates the Host header, and requires a per-run token on actions.

## 8. Gantt Chart

**Table 1: Proposed project timeline (8-week schedule)**

| Task | W1 | W2 | W3 | W4 | W5 | W6 | W7 | W8 |
|---|---|---|---|---|---|---|---|---|
| Requirement study, tool survey, cross-platform telemetry | X | X | | | | | | |
| Telemetry pipeline and per-process sampling | | X | X | | | | | |
| Trajectory module (regression, range, confidence) | | | X | X | | | | |
| Offender detection and what-if estimates | | | | X | X | | | |
| Dashboard (charts, projection, banner) | | | | | X | X | | |
| Permissioned termination, protected list, audit log, browser tabs | | | | | | X | X | |
| Testing with simulated workloads | | | | | | X | X | |
| Documentation, report and presentation | | | | | | | X | X |

## 9. Future Work

- **SMART disk trends:** track reallocated, pending and uncorrectable sector counts over days using `smartctl` on Linux.
- **Remote (server-side) termination:** a `--remote user@host` mode that runs the same detect-confirm-terminate flow over SSH with key-based authentication, an allowlist and an audit log. It is left out of the MVP because it adds authentication and authorisation risk that the project scope excludes.
- **Better models:** saturating-curve fits for temperature, and per-process attribution with disk and network I/O.
- **Service mode:** run as a systemd unit or Windows service with desktop notifications.

## 10. References

1. psutil Documentation, https://psutil.readthedocs.io/
2. The Linux Kernel Documentation - `/proc` Filesystem, https://www.kernel.org/doc/html/latest/filesystems/proc.html
3. Microsoft Docs - Win32_PerfFormattedData_Counters_ThermalZoneInformation, https://learn.microsoft.com/
4. smartmontools Documentation, https://www.smartmontools.org/
5. Chrome DevTools Protocol HTTP endpoints, https://chromedevtools.github.io/devtools-protocol/
6. Netdata Documentation, https://learn.netdata.cloud/
7. sysstat (sar) Documentation, https://github.com/sysstat/sysstat
8. Python `http.server` Documentation, https://docs.python.org/3/library/http.server.html


