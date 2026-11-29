"""Chromium-family browser awareness (Chrome, Edge, Brave).

Chrome renders every tab/site in its own process, but the OS only shows
``chrome.exe --type=renderer``. Mapping a process to a tab title needs a
DevTools websocket session, which would add a dependency, so Sentinel is
deliberately honest about what it can and cannot know:

  * It always identifies the *kind* of process (renderer, GPU, extension,
    utility) from the command line.
  * If the browser was started with ``--remote-debugging-port=PORT`` (plus
    ``--user-data-dir=<dir>``, which Chrome 136+ requires) it can
    list the real open tabs (title + URL) and close ONE tab without touching
    the others, using the local HTTP endpoint ``/json/close/<id>``.
  * Killing a renderer PID closes every tab hosted by it (Chrome shows
    "Aw, Snap!" and the tabs can be reloaded).
"""

import json
import re
import urllib.request
from typing import Dict, List, Optional

BROWSERS = {"chrome", "msedge", "brave", "chromium", "chromium-browser",
            "google-chrome", "opera", "vivaldi"}

_PORT_RE = re.compile(r"--remote-debugging-port=(\d+)")
_TYPE_RE = re.compile(r"--type=([a-z\-]+)")


def is_browser(app: str) -> bool:
    return app in BROWSERS


def process_kind(cmd: str) -> str:
    m = _TYPE_RE.search(cmd or "")
    if not m:
        return "browser"
    t = m.group(1)
    if t == "utility" and "--utility-sub-type" in cmd:
        sub = re.search(r"--utility-sub-type=([\w\.]+)", cmd)
        return f"utility ({sub.group(1).split('.')[-1]})" if sub else "utility"
    if t == "renderer" and "--extension-process" in cmd:
        return "extension"
    return t


def find_debug_port(cmds: List[str]) -> Optional[int]:
    for c in cmds:
        m = _PORT_RE.search(c or "")
        if m:
            return int(m.group(1))
    return None


def list_tabs(port: int, timeout: float = 1.5) -> List[Dict]:
    try:
        with urllib.request.urlopen(
                f"http://127.0.0.1:{port}/json/list", timeout=timeout) as r:
            data = json.loads(r.read().decode("utf-8"))
    except Exception:
        return []
    return [{"id": t["id"], "title": t.get("title", "")[:120],
             "url": t.get("url", "")[:200]}
            for t in data if t.get("type") == "page"]


def close_tab(port: int, tab_id: str, timeout: float = 3.0) -> bool:
    if not re.fullmatch(r"[A-Za-z0-9\-]+", tab_id or ""):
        return False
    try:
        with urllib.request.urlopen(
                f"http://127.0.0.1:{port}/json/close/{tab_id}", timeout=timeout) as r:
            return r.status == 200
    except Exception:
        return False
