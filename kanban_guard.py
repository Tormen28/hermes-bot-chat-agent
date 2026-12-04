"""Board-driven kanban guard: ``kanban_lock``, ``wait_for_god`` and the ``kanban_create`` patch.

These are the pure parts of the retired ``team_flow`` module (v1.0 recorte): the
plugin no longer keeps its own delivery store, background queue or team state —
the core owns the board and its native waits — but the two guard rules that
protect the board still make sense, and they never wrote anything:

* ``kanban_lock``  the model may not bypass the board: no direct ``kanban.db``
  writes, no ``hermes kanban`` mutations, no card created already finished, no
  spoofing the user or a pre-approval.
* ``wait_for_god``  a card owned by a configured teammate (or any of its open
  descendants) cannot be closed before that teammate delivers: no false "listo".
* ``kanban_create`` with a team configured: the assignee must be one of
  ``team.assignees`` and an ``idempotency_key`` is derived from
  (session, assignee, title) so a retried request does not duplicate the card.

Everything here is read-only and fail-open on I/O: a missing or unreadable board
degrades to the keyword checks. Language/role decisions stay in ``__init__``.
"""
from __future__ import annotations

import hashlib
import logging
import re
import sqlite3
from pathlib import Path
from typing import Any, Optional

import team_config

logger = logging.getLogger(__name__)

# Task columns the wait check reads, when the board has them.
_TASK_FIELDS = (
    "id", "title", "assignee", "status", "result",
    "started_at", "session_id", "idempotency_key",
)
_CLOSE_TOOLS = {"kanban_complete", "kanban_request_review", "kanban_archive"}
_WRITE_TOOLS = {"write_file", "patch", "delete_file", "remove_file", "rm", "str_replace", "apply_patch"}
_SPOOF_KEYS = (
    "impersonate", "as_user", "as_user_id", "pretend_user",
    "on_behalf_of", "act_as_user", "pre_approved", "preapproved", "already_approved",
)
_USERISH = {"user", "human", "the user", "the_user"}
_PREFINISHED = {"done", "archived", "review", "complete", "completed", "approved"}
_DB_PATH_RE = re.compile(r"kanban\.db|kanban[/\\]+boards[/\\]", re.I)
_PY_OR_SQL_RE = re.compile(r"\b(sqlite3|python3?)\b", re.I)
_SQL_WRITE_RE = re.compile(r"\b(INSERT|UPDATE|DELETE|DROP|REPLACE|ALTER|CREATE|ATTACH)\b", re.I)
_RM_RE = re.compile(r"\b(rm|unlink|rmdir|del|Remove-Item|shutil\.rmtree|os\.remove)\b", re.I)
_CLI_RE = re.compile(r"\bhermes\s+kanban\b([^\n;&|]*)", re.I)
_CLI_MUTATE_RE = re.compile(
    r"\b(complete|create|assign|reassign|link|unlink|unblock|block|archive|"
    r"delete|rm|comment|attach|init|edit|update|move)\b",
    re.I,
)
_SPOOF_CMD_RE = re.compile(
    r"(--as-user\b|--impersonate\b|\bimpersonat\w*|"
    r"--created-by\s+['\"]?(user|human)\b|"
    r"\bcreated_by\s*[:=]\s*['\"]?(user|human)\b)",
    re.I,
)
_TASK_ID_RE = re.compile(r"\b(t_[A-Za-z0-9_-]{4,})\b")


# ---------------------------------------------------------------- arguments
def _args(args: Any) -> dict[str, Any]:
    return args if isinstance(args, dict) else {}


def task_id(args: Any) -> str:
    a = _args(args)
    for key in ("task_id", "id", "task"):
        val = a.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()
    ids = a.get("ids")
    if isinstance(ids, (list, tuple)) and ids and isinstance(ids[0], str) and ids[0].strip():
        return ids[0].strip()
    return ""


def _paths(a: dict[str, Any]) -> list[str]:
    found = []
    for key in ("path", "file_path", "filename", "target_file", "file", "destination"):
        val = a.get(key)
        if isinstance(val, str) and val.strip():
            found.append(val)
    return found


def _blob(a: dict[str, Any]) -> str:
    return "\n".join(str(a.get(k) or "") for k in ("command", "cmd", "code", "script"))


def _truthy(val: Any) -> bool:
    if isinstance(val, str):
        return val.strip().lower() not in {"", "0", "false", "no", "off"}
    return bool(val)


def _is_god(name: Any, keys: set[str]) -> bool:
    return str(name or "").strip().lower() in keys


# ---------------------------------------------------------------- kanban_lock
def _db_write(blob: str) -> bool:
    if not _DB_PATH_RE.search(blob):
        return False
    return bool(_PY_OR_SQL_RE.search(blob) or _SQL_WRITE_RE.search(blob) or _RM_RE.search(blob))


def lock_detail(tool_name: str, args: Any) -> Optional[str]:
    """Return a short reason when the call bypasses the kanban lock."""
    name = (tool_name or "").strip().lower()
    a = _args(args)
    for key in _SPOOF_KEYS:
        if key in a and _truthy(a.get(key)):
            return "Impersonating the user or pre-approving the card is blocked."
    for key in ("created_by", "actor", "author"):
        if str(a.get(key) or "").strip().lower() in _USERISH:
            return "Claiming to be the user is blocked."
    blob = _blob(a)
    if blob and (_SPOOF_CMD_RE.search(blob) or _db_write(blob)):
        return "Direct kanban.db writes and hermes kanban mutations are blocked."
    if blob:
        for _match in _CLI_RE.finditer(blob):
            if _CLI_MUTATE_RE.search(_match.group(1) or ""):
                return "Direct kanban.db writes and hermes kanban mutations are blocked."
    if name in _WRITE_TOOLS and any(_DB_PATH_RE.search(p) for p in _paths(a)):
        return "Writing kanban.db directly is blocked."
    if name == "kanban_create":
        status = str(a.get("status") or "").strip().lower()
        if status in _PREFINISHED:
            return "Creating a card that is already finished is blocked."
        if _truthy(a.get("result")):
            return "Creating a card with a finished result is blocked."
    return None


# ---------------------------------------------------------------- kanban_create
def idempotency_key(session_id: str, assignee: str, title: str) -> str:
    title_norm = re.sub(r"\s+", " ", str(title or "").strip().lower())
    raw = "|".join([(session_id or "").strip(),
                    str(assignee or "").strip().lower(), title_norm])
    return "bca-" + hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]


def create_patch(args: Any, session_id: str) -> Optional[dict[str, str]]:
    """The ``idempotency_key`` to add to a ``kanban_create`` call, or None."""
    a = _args(args)
    existing = a.get("idempotency_key")
    if existing is None:
        existing = a.get("idempotencyKey")
    if isinstance(existing, str) and existing.strip():
        return None
    return {"idempotency_key": idempotency_key(
        session_id, str(a.get("assignee") or ""), str(a.get("title") or ""))}


# ---------------------------------------------------------------- board (read-only)
class _Board:
    def __init__(self, kind: str, conn: Optional[sqlite3.Connection] = None):
        self.kind = kind  # ok | missing | unreadable
        self.conn = conn


def open_board(path: Optional[Path]) -> _Board:
    if path is None or not Path(path).is_file():
        return _Board("missing")
    try:
        conn = sqlite3.connect(f"file:{Path(path).as_posix()}?mode=ro", uri=True, timeout=1.5)
        conn.row_factory = sqlite3.Row
        return _Board("ok", conn)
    except sqlite3.Error:
        return _Board("unreadable")


def _columns(conn: sqlite3.Connection, table: str) -> set[str]:
    try:
        return {str(r[1]) for r in conn.execute(f"PRAGMA table_info({table})")}
    except sqlite3.Error:
        return set()


def _has_table(conn: sqlite3.Connection, table: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ? LIMIT 1", (table,)
    ).fetchone()
    return row is not None


def _row_dict(row: sqlite3.Row, fields: tuple[str, ...]) -> dict[str, Any]:
    keys = set(row.keys())
    return {name: row[name] for name in fields if name in keys}


def _fetch_task(conn: sqlite3.Connection, task_id_: str) -> Optional[dict[str, Any]]:
    if not task_id_ or not _has_table(conn, "tasks"):
        return None
    have = _columns(conn, "tasks")
    fields = [name for name in _TASK_FIELDS if name in have]
    if "id" not in fields:
        return None
    sql = f"SELECT {', '.join(fields)} FROM tasks WHERE id = ? LIMIT 1"
    row = conn.execute(sql, (task_id_,)).fetchone()
    if row is None:
        return None
    return _row_dict(row, _TASK_FIELDS)


def _children(conn: sqlite3.Connection, parent_id: str) -> list[dict[str, Any]]:
    if not _has_table(conn, "task_links") or not _has_table(conn, "tasks"):
        return []
    link_cols = _columns(conn, "task_links")
    if "parent_id" not in link_cols or "child_id" not in link_cols:
        return []
    have = _columns(conn, "tasks")
    fields = [name for name in ("id", "title", "assignee", "status", "result") if name in have]
    if "id" not in fields:
        return []
    select = ", ".join(f"c.{name}" for name in fields)
    rows = conn.execute(
        f"SELECT {select} FROM task_links l JOIN tasks c ON c.id = l.child_id WHERE l.parent_id = ?",
        (parent_id,),
    ).fetchall()
    return [_row_dict(row, ("id", "title", "assignee", "status", "result")) for row in rows]


def _status_of(row: Optional[dict[str, Any]]) -> str:
    if not row:
        return ""
    return str(row.get("status") or "").strip().lower()


def _open_descendant(conn: sqlite3.Connection, task_id_: str, keys: set[str],
                     depth: int = 6) -> Optional[dict[str, Any]]:
    seen: set[str] = set()

    def walk(tid: str, left: int) -> Optional[dict[str, Any]]:
        if left < 0 or not tid or tid in seen:
            return None
        seen.add(tid)
        for child in _children(conn, tid):
            cid = str(child.get("id") or "")
            if _is_god(child.get("assignee"), keys) and _status_of(child) != "done":
                return child
            found = walk(cid, left - 1)
            if found:
                return found
        return None

    return walk(task_id_, depth)


def wait_detail(tool_name: str, args: Any, keys: set[str], board: _Board,
                worker_task: str = "") -> Optional[str]:
    """Why closing this card would be a false "done", or None."""
    if (tool_name or "").strip().lower() not in _CLOSE_TOOLS or not keys:
        return None
    a = _args(args)
    tid = task_id(a)
    if worker_task and tid and worker_task == tid:
        return None  # the teammate's own worker is the one closing its card
    assignee_arg = str(a.get("assignee") or "").strip()
    if board.kind != "ok":
        if _is_god(assignee_arg, keys):
            return f"Waiting for {assignee_arg} to deliver {tid or 'card'}."
        return None
    assert board.conn is not None
    root = _fetch_task(board.conn, tid) if tid else None
    assignee = str((root or {}).get("assignee") or assignee_arg).strip()
    if _is_god(assignee, keys) and _status_of(root) != "done":
        who = assignee or assignee_arg
        ident = str((root or {}).get("id") or tid or "card")
        return f"Waiting for {who} to deliver {ident}."
    if tid:
        hit = _open_descendant(board.conn, tid, keys)
        if hit:
            return f"Waiting for {hit.get('assignee')} to deliver {hit.get('id')}."
    return None


# ---------------------------------------------------------------- decision
def assignee_detail(assignee: str, assignees: list[str], keys: set[str]) -> Optional[str]:
    """Why this assignee cannot take background work, or None."""
    name = str(assignee or "").strip()
    if not name or _is_god(name, keys):
        return None
    if keys:
        return (f"Assign background work only to a configured profile "
                f"({', '.join(assignees)}); '{name}' is not one.")
    return (f"No profile is configured for background work (team.assignees is empty); "
            f"'{name}' is not one. Add the profile to team.assignees to allow it.")


def evaluate(tool_name: str, args: Any, *, kanban_lock: bool, wait_for_god: bool,
             assignees: list[str], db_path: Optional[Path] = None,
             session_id: str = "", worker_task: str = "") -> dict[str, Any]:
    """One decision for ``pre_tool_call``: ``{"rule", "detail", "modify"}``.

    ``rule`` is the blocked rule name (or None), ``modify`` the patched
    arguments to hand back to the core (or None). Never raises on board I/O.
    """
    keys = team_config.god_keys([str(n) for n in (assignees or [])])
    if kanban_lock:
        detail = lock_detail(tool_name, args)
        if detail:
            return {"rule": "kanban_lock", "detail": detail, "modify": None}
    if wait_for_god and keys:
        board = open_board(db_path)
        try:
            detail = wait_detail(tool_name, args, keys, board, worker_task)
        except sqlite3.Error:
            detail = None
            if _is_god(_args(args).get("assignee"), keys):
                detail = (f"Waiting for {_args(args).get('assignee')} to deliver "
                          f"{task_id(args) or 'card'}.")
        finally:
            if board.conn is not None:
                board.conn.close()
        if detail:
            return {"rule": "wait_for_god", "detail": detail, "modify": None}
    if kanban_lock and (tool_name or "").strip().lower() == "kanban_create":
        problem = assignee_detail(str(_args(args).get("assignee") or ""), list(assignees or []), keys)
        if problem:
            return {"rule": "team_assignee", "detail": problem, "modify": None}
        if keys:
            # An unassigned card with no team configured is the user's own
            # work, not background work: no key, no patch.
            patch = create_patch(args, session_id)
            if patch:
                return {"rule": None, "detail": "", "modify": patch}
    return {"rule": None, "detail": "", "modify": None}
