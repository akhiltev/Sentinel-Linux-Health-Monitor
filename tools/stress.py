"""Demo workload generators. Run in a separate terminal while Sentinel runs.

    python tools/stress.py cpu              # burn one core (sustained-CPU offender)
    python tools/stress.py leak --mb-per-s 20 --max-mb 1500
    python tools/stress.py both

Everything stops with Ctrl+C or after --seconds. The leak is capped by
--max-mb so it cannot take the machine down.
"""

import argparse
import sys
import time


def burn(seconds):
    end = time.time() + seconds
    x = 0
    while time.time() < end:
        x = (x * 31 + 7) % 1000003


def leak(mb_per_s, max_mb, seconds):
    hog = []
    end = time.time() + seconds
    while time.time() < end and len(hog) < max_mb:
        for _ in range(int(mb_per_s)):
            hog.append(bytearray(b"\x01" * 1024 * 1024))
        time.sleep(1)
        print(f"holding {len(hog)} MB", flush=True)
    time.sleep(max(0, end - time.time()))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["cpu", "leak", "both"])
    ap.add_argument("--seconds", type=float, default=600)
    ap.add_argument("--mb-per-s", type=float, default=20)
    ap.add_argument("--max-mb", type=int, default=1500)
    a = ap.parse_args()
    try:
        if a.mode == "cpu":
            burn(a.seconds)
        elif a.mode == "leak":
            leak(a.mb_per_s, a.max_mb, a.seconds)
        else:
            import threading
            threading.Thread(target=leak, args=(a.mb_per_s, a.max_mb, a.seconds), daemon=True).start()
            burn(a.seconds)
    except KeyboardInterrupt:
        sys.exit(0)


if __name__ == "__main__":
    main()
