"""Sentinel entry point.

    python -m sentinel                 # monitor + dashboard on http://127.0.0.1:8765
    python -m sentinel --dry-run       # never actually terminate anything
    python -m sentinel --cli           # terminal report only (no dashboard)
"""

import argparse
import sys
import time
import webbrowser

from .collector import is_elevated
from .config import Config
from .engine import Engine
from .predict import fmt_duration
from .server import make_server


def run_cli(engine: Engine, cfg: Config) -> None:
    try:
        while True:
            time.sleep(cfg.interval)
            s = engine.get_snapshot()
            if not s.get("ready"):
                continue
            print("\033[2J\033[H" if sys.stdout.isatty() else "-" * 60)
            print(f"Sentinel [{s['platform']}]  overall: {s['overall'].upper()}"
                  f"  samples: {s['samples']}")
            for m in s["metrics"].values():
                cur = "n/a" if m["current"] is None else f"{m['current']} {m['unit']}"
                print(f"  {m['label']:<18} {cur:<12} [{m['level']}]  {m['text']}")
            if s["soonest"]:
                so = s["soonest"]
                print(f"\nSoonest projected failure: {so['label']} in "
                      f"~{fmt_duration(so['eta_s'])} ({so['confidence']} confidence)")
            for o in s["offenders"][:5]:
                print(f"\n! {o['reason']}\n  {o['what_if']['text']}")
    except KeyboardInterrupt:
        pass


def main() -> None:
    ap = argparse.ArgumentParser(prog="sentinel")
    ap.add_argument("--port", type=int, default=Config.port)
    ap.add_argument("--interval", type=float, default=Config.interval)
    ap.add_argument("--dry-run", action="store_true",
                    help="never terminate anything; log what would happen")
    ap.add_argument("--cli", action="store_true", help="terminal output only")
    ap.add_argument("--no-browser", action="store_true")
    ap.add_argument("--allow-root", action="store_true",
                    help="allow running as root/Administrator (not recommended)")
    a = ap.parse_args()

    if is_elevated() and not a.allow_root:
        sys.exit("Refusing to run as root/Administrator: Sentinel could then "
                 "terminate system services. Run as a normal user, or pass "
                 "--allow-root (or --dry-run with --allow-root) to override.")

    cfg = Config(port=a.port, interval=a.interval, dry_run=a.dry_run)
    engine = Engine(cfg)
    engine.start()

    if a.cli:
        run_cli(engine, cfg)
        return

    try:
        server = make_server(engine, cfg.port, cfg.dashboard_dir)
    except OSError as e:
        sys.exit(f"Cannot start on port {cfg.port}: {e}")
    url = f"http://127.0.0.1:{cfg.port}/"
    print(f"Sentinel running at {url}  (dry-run: {cfg.dry_run})  Ctrl+C to stop")
    if not a.no_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        engine.stop()
        server.server_close()


if __name__ == "__main__":
    main()
