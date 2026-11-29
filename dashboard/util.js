"use strict";
const COLORS = {ok: "#3fb950", warning: "#d29922", critical: "#f85149", unknown: "#6e7681"};
let token = null;

function el(tag, props, ...kids) {
  const e = document.createElement(tag);
  if (props) for (const [k, v] of Object.entries(props)) {
    if (k === "class") e.className = v;
    else if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
    else e[k] = v;
  }
  for (const k of kids) e.append(k);
  return e;
}

function fmtDur(s) {
  if (s == null) return "unknown";
  if (s < 90) return Math.round(s) + " s";
  if (s < 5400) return Math.round(s / 60) + " min";
  if (s < 172800) return (s / 3600).toFixed(1) + " h";
  return (s / 86400).toFixed(1) + " days";
}

async function api(path, body) {
  if (!token) token = (await (await fetch("/api/session")).json()).token;
  const r = await fetch(path, {method: "POST",
    headers: {"Content-Type": "application/json", "X-Sentinel-Token": token},
    body: JSON.stringify(body)});
  return r.json();
}

/* Chart: history (blue), projection (dashed amber), critical line (red). */
function drawChart(canvas, m) {
  const dpr = window.devicePixelRatio || 1;
  const w = canvas.clientWidth, h = canvas.clientHeight;
  canvas.width = w * dpr; canvas.height = h * dpr;
  const g = canvas.getContext("2d");
  g.scale(dpr, dpr);
  g.clearRect(0, 0, w, h);
  const hist = m.history;
  if (hist.length < 2) { g.fillStyle = "#8b98a5"; g.fillText("collecting...", 8, 16); return; }
  const proj = m.forecast.projection;
  const projLen = proj ? proj[1][0] - proj[0][0] : 0;     // seconds ahead
  const xmin = Math.min(hist[0][0], -120);
  const xmax = Math.max(0, projLen);
  const ys = hist.map(p => p[1]).concat([m.crit]);
  if (proj) ys.push(proj[1][1]);
  let ymin = Math.min(...ys), ymax = Math.max(...ys);
  const pad = (ymax - ymin) * 0.12 || 1; ymin -= pad; ymax += pad;
  const X = x => 4 + (x - xmin) / ((xmax - xmin) || 1) * (w - 8);
  const Y = y => h - 4 - (y - ymin) / ((ymax - ymin) || 1) * (h - 8);

  g.strokeStyle = COLORS.critical; g.setLineDash([6, 4]); g.lineWidth = 1;
  g.beginPath(); g.moveTo(0, Y(m.crit)); g.lineTo(w, Y(m.crit)); g.stroke();
  g.fillStyle = COLORS.critical; g.font = "10px sans-serif";
  g.fillText("critical", 4, Y(m.crit) - 3);

  g.setLineDash([]); g.strokeStyle = "#58a6ff"; g.lineWidth = 1.6; g.beginPath();
  hist.forEach((p, i) => i ? g.lineTo(X(p[0]), Y(p[1])) : g.moveTo(X(p[0]), Y(p[1])));
  g.stroke();

  if (proj) {
    g.setLineDash([4, 4]); g.strokeStyle = COLORS.warning; g.beginPath();
    g.moveTo(X(0), Y(proj[0][1])); g.lineTo(X(projLen), Y(proj[1][1]));
    g.stroke(); g.setLineDash([]);
    if (m.forecast.eta_s != null && m.forecast.eta_s <= projLen + 1) {
      g.fillStyle = COLORS.critical; g.beginPath();
      g.arc(X(projLen), Y(proj[1][1]), 4, 0, 6.3); g.fill();
    }
  }
}
