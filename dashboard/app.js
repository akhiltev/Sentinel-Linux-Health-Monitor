"use strict";
let busy = false;

function renderCards(metrics) {
  const box = document.getElementById("cards");
  const order = ["mem_avail_mb", "swap_used_pct", "cpu_temp_c", "disk_free_pct", "cpu_pct"];
  if (box.children.length !== order.length) {
    box.replaceChildren();
    for (const k of order) {
      box.append(el("div", {class: "card", id: "card-" + k},
        el("div", {class: "top"}, el("b", {class: "lbl"}), el("span", {class: "val"})),
        el("canvas"), el("div", {class: "fc"})));
    }
  }
  for (const k of order) {
    const m = metrics[k], c = document.getElementById("card-" + k);
    c.className = "card " + m.level;
    c.querySelector(".lbl").textContent = m.label;
    c.querySelector(".val").textContent = m.current == null ? "n/a" : m.current + " " + m.unit;
    let t = m.text;
    if (m.forecast.status === "projected") t += ". " + m.forecast.note;
    if (k === "cpu_temp_c" && m.current == null) t = "Temperature sensor not available on this machine.";
    c.querySelector(".fc").textContent = t;
    drawChart(c.querySelector("canvas"), m);
  }
}

function confirmDialog(title, body, okLabel) {
  return new Promise(resolve => {
    const modal = document.getElementById("modal");
    const ok = document.getElementById("m-ok"), cancel = document.getElementById("m-cancel");
    document.getElementById("m-title").textContent = title;
    document.getElementById("m-body").textContent = body;
    ok.textContent = okLabel;
    modal.classList.remove("hidden");
    busy = true;
    const done = v => { modal.classList.add("hidden"); busy = false; resolve(v); };
    ok.onclick = () => done(true);
    cancel.onclick = () => done(false);
  });
}

async function terminate(o) {
  const ok = await confirmDialog("Terminate " + o.name + "?",
    o.reason + " " + o.what_if.text + " (PID " + o.pid + ")", "Terminate");
  if (!ok) return;
  let r = await api("/api/terminate", {pid: o.pid, force: false});
  if (r.outcome === "still_running") {
    const f = await confirmDialog("Force kill " + o.name + "?",
      r.message + " Force killing ends it immediately.", "Force kill");
    if (f) r = await api("/api/terminate", {pid: o.pid, force: true});
  }
  alert(r.message || "Done");
}

async function closeTab(o, t) {
  const ok = await confirmDialog("Close this tab?",
    (t.title || "(untitled)") + " - " + t.url, "Close tab");
  if (!ok) return;
  const r = await api("/api/close_tab", {port: o.browser_port, tab_id: t.id});
  alert(r.message || "Done");
}

function renderOffenders(list) {
  if (busy) return;
  const box = document.getElementById("offenders");
  box.replaceChildren();
  if (!list.length) { box.append(el("div", {class: "none"}, "No sustained heavy processes detected.")); return; }
  for (const o of list) {
    const card = el("div", {class: "off"},
      el("div", {class: "why"}, o.reason), el("div", {class: "whatif"}, o.what_if.text));
    if (o.note) card.append(el("div", {class: "muted small"}, o.note));
    if (o.tabs && o.tabs.length) {
      const tb = el("div", {class: "tabs"},
        el("div", {class: "small muted"}, "Open tabs (close only the one you choose):"));
      for (const t of o.tabs) {
        tb.append(el("div", {class: "tab"}, el("span", {title: t.url}, t.title || t.url),
          el("button", {onclick: () => closeTab(o, t)}, "Close tab")));
      }
      card.append(tb);
    }
    const btn = el("button", {class: "danger", onclick: () => terminate(o)}, "Terminate " + o.name);
    if (!o.can_terminate) { btn.disabled = true; btn.title = o.blocked_reason || ""; }
    card.append(btn);
    if (!o.can_terminate) card.append(el("span", {class: "muted small"}, "  " + o.blocked_reason));
    box.append(card);
  }
}

function renderMisc(s) {
  const tb = document.querySelector("#apps tbody");
  tb.replaceChildren();
  for (const a of s.top_apps) {
    tb.append(el("tr", null, el("td", null, a.app), el("td", null, String(a.procs)),
      el("td", null, a.cpu_pct.toFixed(1)), el("td", null, a.rss_mb.toFixed(0))));
  }
  const ul = document.getElementById("audit");
  ul.replaceChildren();
  if (!s.audit.length) ul.append(el("li", {class: "muted"}, "No actions taken yet."));
  for (const a of s.audit) {
    ul.append(el("li", null, a.time + "  " + (a.name || a.tab || "") + " - " + a.outcome +
      (a.dry_run ? " (dry run)" : "")));
  }
}

function renderBanner(s) {
  const b = document.getElementById("banner");
  b.className = "banner " + s.overall;
  const so = s.soonest;
  if (so && so.status === "breached") {
    b.textContent = so.label + " is already at a critical level.";
  } else if (so) {
    b.textContent = "At the current trend, " + so.label.toLowerCase() +
      " reaches a critical level in about " + fmtDur(so.eta_s) + " (range " +
      fmtDur(so.eta_min_s) + " to " + fmtDur(so.eta_max_s) + ", " + so.confidence + " confidence).";
    if (s.offenders.length) b.textContent += " Main suspect: " + s.offenders[0].name +
      " (PID " + s.offenders[0].pid + ").";
  } else if (s.samples < 10) {
    b.textContent = "Collecting data... predictions appear after about " +
      Math.ceil(10 * s.interval) + " seconds.";
  } else {
    b.textContent = "No failure projected from current trends.";
  }
}

async function tick() {
  try {
    const s = await (await fetch("/api/state")).json();
    if (!s.ready) return;
    document.getElementById("platform").textContent = s.platform;
    document.getElementById("drybadge").classList.toggle("hidden", !s.dry_run);
    const p = document.getElementById("overall");
    p.className = "pill " + s.overall; p.textContent = s.overall.toUpperCase();
    renderBanner(s); renderCards(s.metrics); renderOffenders(s.offenders); renderMisc(s);
  } catch (e) {
    document.getElementById("banner").textContent = "Cannot reach Sentinel backend.";
  }
}
tick(); setInterval(tick, 2000);
