"""Runtime configuration for Sentinel."""

from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


@dataclass
class Config:
    # Sampling
    interval: float = 2.0            # seconds between samples
    history_len: int = 3600          # samples kept in memory per metric

    # Trajectory prediction
    window_s: float = 600.0          # regression window (seconds)
    min_points: int = 8              # minimum samples before predicting

    # Offender detection
    cpu_core_pct: float = 80.0       # "busy" = at least this % of ONE core
    sustain_s: float = 30.0          # busy for this long => flagged
    leak_mb_min: float = 20.0        # RSS growth (MB/min) => flagged
    leak_window_s: float = 90.0      # window used to measure RSS growth

    # Actions
    dry_run: bool = False            # if True, never actually terminate
    kill_grace_s: float = 5.0        # wait after SIGTERM before offering force

    # Server
    port: int = 8765

    # Storage
    data_dir: Path = ROOT / "data"
    dashboard_dir: Path = ROOT / "dashboard"
