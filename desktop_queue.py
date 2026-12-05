"""Desktop creation queue: how a queued profile reaches the stock Bots panel.

Split out of the old ``panteon_auto`` module when the automatic offer was retired (v1.0 of
bot-chat-agent). The plugin never creates a profile by itself: ``panteon.core_create`` enqueues one
request here, the Desktop half picks it up from the plugin status feed and calls the stock
``profiles.create`` gateway RPC, then reports back through ``record_result``.

State lives in one JSON file under the plugin home. Every function is pure given its inputs and
that file, so it is unit-tested without a Hermes core.
"""
from __future__ import annotations

import json
import os
import time
import uuid
from pathlib import Path
from typing import Any, Callable

import panteon as _p

STATE_FILENAME = "panteon-requests.json"
DESKTOP_SEEN_TTL_SECONDS = 90
REQUEST_TTL_SECONDS = 10 * 60

_BOT_LOOK = {
    "daedalus": ("hexagon", "Code"), "iris": ("cloud", "Design"), "athena": ("circle", "Research"),
    "calliope": ("pill", "Writing"), "dionysus": ("triangle", "Games"), "nike": ("squircle", "QA"),
    "mnemosyne": ("blob", "Docs"),
}


def bot_meta_for(preset: str, now_ms: int | None = None) -> dict[str, Any]:
    shape, _role = _BOT_LOOK.get(preset, ("circle", ""))
    return {"shape": shape, "imageKind": "shape", "title": str(preset or "").capitalize(),
            "created": int(now_ms if now_ms is not None else time.time() * 1000)}


# -- state -----------------------------------------------------------------------------------

def state_path(home: Path | None = None) -> Path:
    import status_panel
    return status_panel._home(home) / "bot-chat-agent" / STATE_FILENAME


def load_state(path: Path | None = None) -> dict[str, Any]:
    try:
        data = json.loads((path or state_path()).read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def save_state(state: dict[str, Any], path: Path | None = None) -> bool:
    try:
        dest = path or state_path()
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = str(dest.parent / f".panteon-req-{os.getpid()}-{uuid.uuid4().hex[:8]}.json")
        with open(tmp, "w", encoding="utf-8") as fh:
            fh.write(json.dumps(state, ensure_ascii=False, indent=2))
        os.replace(tmp, dest)
        return True
    except Exception:
        return False


# -- Desktop handshake -----------------------------------------------------------------------

def mark_desktop_seen(*, now: float | None = None, path: Path | None = None) -> None:
    st = load_state(path)
    st["desktop_seen"] = float(now if now is not None else time.time())
    save_state(st, path)


def desktop_ready(*, now: float | None = None, path: Path | None = None) -> bool:
    seen = float(load_state(path).get("desktop_seen") or 0)
    return seen > 0 and (now if now is not None else time.time()) - seen <= DESKTOP_SEEN_TTL_SECONDS


def pending_requests(*, now: float | None = None, path: Path | None = None) -> list[dict[str, Any]]:
    t = now if now is not None else time.time()
    out = []
    for r in load_state(path).get("requests", []):
        if isinstance(r, dict) and r.get("status") == "pending" and t - float(r.get("ts") or 0) <= REQUEST_TTL_SECONDS:
            row = {k: r.get(k) for k in ("id", "name", "preset", "soul", "description", "clone_from", "ui_meta")}
            row["kind"] = r.get("kind") or "create"  # entries from older versions had no kind
            out.append(row)
    return out


def enqueue_meta(name: str, ui_meta: dict[str, Any], *, now: float | None = None,
                 path: Path | None = None) -> dict[str, Any]:
    """Queue a ``ui_meta`` write for the Desktop half (``profiles.configure``).

    ``ui_meta`` is desired state, not a command, so a newer request for the same
    profile *supersedes* any pending one instead of queueing behind it: an
    enrol followed by an unenrol must land as "off", never as the stale pair.
    """
    st = load_state(path)
    t = float(now if now is not None else time.time())
    reqs = [r for r in st.get("requests", []) if isinstance(r, dict)]
    for r in reqs:
        if (r.get("kind") == "ui_meta" and r.get("name") == name
                and r.get("status") == "pending"):
            r["status"] = "superseded"
    req = {"id": uuid.uuid4().hex[:12], "kind": "ui_meta", "name": name, "preset": "",
           "ts": t, "status": "pending", "ui_meta": dict(ui_meta or {}), "clone_from": "",
           "soul": "", "description": "", "task": "", "session_id": "", "applied": False}
    reqs.append(req)
    st["requests"] = reqs[-200:]
    save_state(st, path)
    return req


def enqueue_request(preset: str, name: str, *, lang: str = "en", clone_from: str = "default",
                    task: str = "", session_id: str = "", now: float | None = None,
                    path: Path | None = None) -> dict[str, Any]:
    st = load_state(path)
    t = float(now if now is not None else time.time())
    reqs = [r for r in st.get("requests", []) if isinstance(r, dict) and t - float(r.get("ts") or 0) <= 24 * 3600]
    for r in reqs:  # one live request per name
        if r.get("name") == name and r.get("status") in ("pending", "created"):
            return r
    req = {"id": uuid.uuid4().hex[:12], "kind": "create", "name": name, "preset": preset, "ts": t, "status": "pending",
           "soul": _p.soul_for(preset, lang) if preset in getattr(_p, "PRESETS", {}) else "",
           "description": _p.description_for(preset, lang) if preset in getattr(_p, "PRESETS", {}) else "",
           "clone_from": clone_from or "default", "ui_meta": bot_meta_for(preset or name, int(t * 1000)),
           "task": (task or "")[:600], "session_id": session_id or "", "applied": False}
    reqs.append(req)
    st["requests"] = reqs
    save_state(st, path)
    return req


def record_result(req_id: str, ok: bool, *, error: str = "", now: float | None = None,
                  path: Path | None = None) -> bool:
    st = load_state(path)
    hit = False
    for r in st.get("requests", []):
        if isinstance(r, dict) and r.get("id") == req_id and r.get("status") == "pending":
            r["status"] = "created" if ok else "failed"
            r["error"] = str(error or "")[:300]
            r["done_ts"] = float(now if now is not None else time.time())
            hit = True
    if hit:
        save_state(st, path)
    return hit


def wait_for_result(req_id: str, timeout: float, *, path: Path | None = None,
                    sleep: Callable[[float], None] = time.sleep, clock: Callable[[], float] = time.monotonic,
                    interval: float = 0.5) -> str:
    """'created' | 'failed' | 'pending' (timed out). Bounded; never raises."""
    end = clock() + max(0.0, timeout)
    while True:
        for r in load_state(path).get("requests", []):
            if isinstance(r, dict) and r.get("id") == req_id and r.get("status") in ("created", "failed"):
                return str(r["status"])
        if clock() >= end:
            return "pending"
        sleep(interval)


def take_finished(*, path: Path | None = None) -> list[dict[str, Any]]:
    st = load_state(path)
    out = []
    for r in st.get("requests", []):
        if isinstance(r, dict) and r.get("status") in ("created", "failed") and not r.get("applied"):
            r["applied"] = True
            out.append(dict(r))
    if out:
        save_state(st, path)
    return out
