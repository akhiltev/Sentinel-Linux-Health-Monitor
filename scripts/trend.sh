#!/usr/bin/env bash
# Offline trend report from data/metrics.csv using awk (no Python needed).
#   ./scripts/trend.sh [csv] [window_seconds]
# Least-squares slope over the last window; prints time until each metric hits
# its critical level. A directional estimate, same method as the dashboard.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
CSV="${1:-$ROOT/data/metrics.csv}"
WINDOW="${2:-600}"
[[ -f "$CSV" ]] || { echo "No data file: $CSV (run Sentinel first)" >&2; exit 1; }

awk -F, -v window="$WINDOW" '
function fmt(s) {
  if (s < 90) return sprintf("%.0f s", s)
  if (s < 5400) return sprintf("%.0f min", s / 60)
  if (s < 172800) return sprintf("%.1f h", s / 3600)
  return sprintf("%.1f days", s / 86400)
}
# columns: ts cpu_pct mem_avail_mb swap_used_pct disk_free_pct cpu_temp_c
NR == 1 { next }
{ n++; for (c = 1; c <= 6; c++) v[n, c] = $c }
END {
  if (n < 8) { print "Not enough data yet (" n " samples)."; exit }
  tlast = v[n, 1]
  split("cpu_pct mem_avail_mb swap_used_pct disk_free_pct cpu_temp_c", name, " ")
  # critical level and direction (+1 danger when rising, -1 when falling)
  crit[2] = 98;  dir[2] = 1       # CPU load %
  crit[3] = 500; dir[3] = -1      # available memory (MB); engine uses max(300, 3% of RAM)
  crit[4] = 90;  dir[4] = 1
  crit[5] = 5;   dir[5] = -1
  crit[6] = 95;  dir[6] = 1
  print "Sentinel trend report (window " window " s, " n " samples)"
  for (c = 2; c <= 6; c++) {
    k = 0; sx = sy = sxx = sxy = 0
    for (i = 1; i <= n; i++) {
      if (v[i, c] == "" || v[i, 1] < tlast - window) continue
      x = v[i, 1] - tlast; y = v[i, c] + 0
      k++; sx += x; sy += y; sxx += x * x; sxy += x * y
    }
    label = name[c - 1]
    if (k < 8) { printf "  %-14s collecting data...\n", label; continue }
    den = k * sxx - sx * sx
    if (den == 0) { printf "  %-14s n/a\n", label; continue }
    slope = (k * sxy - sx * sy) / den
    icpt = (sy - slope * sx) / k
    gap = (crit[c] - icpt) * dir[c]
    rate = slope * dir[c]
    if (gap <= 0)        printf "  %-14s %.1f  CRITICAL now\n", label, icpt
    else if (rate <= 0)  printf "  %-14s %.1f  stable\n", label, icpt
    else                 printf "  %-14s %.1f  critical in ~%s\n", label, icpt, fmt(gap / rate)
  }
}' "$CSV"
