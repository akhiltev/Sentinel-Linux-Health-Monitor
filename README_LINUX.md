# Running Sentinel on Linux

Sentinel runs on Linux with Python 3 and `psutil`. It was tested on Linux in a container (WSL2 kernel, Python 3.12): the 25 unit tests, live leak and CPU detection, and the shell scripts all passed. It has not been tested on a native desktop install, and temperature sensing was not checked because the container had no sensor.

## 1. Requirements

- Python 3.9 or newer, with the `venv` module
- `bash` (for the helper scripts)
- A normal user account. **Sentinel refuses to run as root** unless you pass `--allow-root`, so it can't terminate system services.

Debian/Ubuntu:
```bash
sudo apt update && sudo apt install -y python3 python3-venv
```
Fedora: `sudo dnf install python3`. Arch: `sudo pacman -S python`.

## 2. Quick start (recommended)

```bash
cd ~/Sentinel-Linux-Health-Monitor
chmod +x scripts/*.sh
./scripts/sentinel.sh --dry-run
```

The launcher creates a `.venv` on first run and installs `psutil`. This avoids the "externally-managed-environment" error that Ubuntu 23.04+ and Debian 12+ give for system-wide `pip install`. It also adds `--no-browser` on a machine with no desktop session (for example over SSH).

Open **http://127.0.0.1:8765** in a browser.

`--dry-run` logs what Sentinel would terminate without terminating anything. Remove it when you want real termination.

If you copied the project from Windows and get `bad interpreter: /bin/bash^M`, fix the line endings: `sed -i 's/\r$//' scripts/*.sh`.

## 3. Manual setup

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python -m sentinel --dry-run
```

## 4. Options

| Option | Meaning |
|---|---|
| `--dry-run` | Never terminate anything. Actions are only written to the audit log. |
| `--cli` | Terminal report instead of the dashboard. |
| `--no-browser` | Don't open a browser tab. |
| `--port N` | Dashboard port (default 8765). |
| `--interval S` | Seconds between samples (default 2). |
| `--allow-root` | Allow running as root. Not recommended. |

## 5. Trying it out

In a second terminal, start a capped load (CPU burner plus a memory leak that stops at 1500 MB):

```bash
.venv/bin/python tools/stress.py both --mb-per-s 10 --max-mb 1500
```

Within about a minute the dashboard should show a time-to-critical estimate for available memory and list the burner as an offender. Click **Terminate** and confirm to close it. Press Ctrl+C in the second terminal to stop the load early.

## 6. Awk trend report (no Python needed)

Sentinel logs every sample to `data/metrics.csv`. To get a quick report from that file:

```bash
./scripts/trend.sh                 # last 600 s
./scripts/trend.sh data/metrics.csv 1800
```

The thresholds in this script are fixed (for example 500 MB for available memory), so it can differ slightly from the dashboard, which scales the memory threshold to your RAM.

## 7. Run it in the background (systemd user service)

```bash
mkdir -p ~/.config/systemd/user
cp scripts/sentinel.service ~/.config/systemd/user/
# edit the two paths in the file if the project isn't in ~/Sentinel-Linux-Health-Monitor
systemctl --user daemon-reload
systemctl --user enable --now sentinel.service
systemctl --user status sentinel.service
```

The unit runs as your own user and does not start in dry-run mode. To keep it harmless, add `--dry-run` to the `ExecStart` line. The service is untested.

## 8. Chrome and other browsers

Sentinel always reports what kind of browser process is using resources. Terminating a renderer process closes every tab it hosts. To see and close a **single** tab, start the browser like this:

```bash
google-chrome --remote-debugging-port=9222 --user-data-dir="$HOME/.sentinel-chrome"
```

Chrome 136 and later ignore the port flag on the default profile, so `--user-data-dir` with a separate folder is required. The browser then uses a fresh profile, so you won't see your normal bookmarks or logins in that window. Single-tab closing has not been tested against a real browser.

## 9. Safety

- Sentinel only terminates processes owned by your user.
- System and shell processes (`systemd`, `sshd`, `dockerd`, `cron`, `postgres`, display servers, shells and similar) are on a protected list and can't be terminated.
- A PID is only killed if its start time matches, so a reused PID is never hit by mistake.
- A normal close (SIGTERM) is tried first. Force-kill (SIGKILL) needs a second confirmation.
- Every attempt, including refusals and dry runs, is written to `data/audit.jsonl`.
- The server listens on `127.0.0.1` only, checks the Host header, and requires a per-run token for actions. To use it from another machine, tunnel over SSH: `ssh -L 8765:127.0.0.1:8765 user@host`.

## 10. Troubleshooting

| Problem | Fix |
|---|---|
| `Refusing to run as root` | Run as a normal user. |
| `externally-managed-environment` | Use `./scripts/sentinel.sh` or the manual venv steps above. |
| `Cannot start on port 8765` | Another program uses the port. Use `--port 8766`. |
| Temperature card shows "n/a" | No sensor is exposed (common in VMs and containers). Try `sensors` from `lm-sensors`, or check `/sys/class/thermal`. |
| No browser opens | Expected on a headless machine. Open the URL yourself. |
| Predictions stay on "collecting data" | They need about 10 samples (about 20 s at the default interval). |
| Offenders only appear after a minute | A process must stay busy for 30 s, or its memory growth needs about 55 s of data. |
| Some processes can't be terminated | They belong to another user or are protected. The button shows the reason. |

## 11. Run the tests

```bash
.venv/bin/python -m unittest discover -s tests -t .
```

## Not included

SMART disk trends, remote or server-side termination, and a native Linux desktop test. See `docs/Project_Proposal.md` for the plan.
