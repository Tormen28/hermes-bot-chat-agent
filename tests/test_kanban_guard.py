"""Board-driven kanban guard: kanban_lock, wait_for_god and the kanban_create patch.

These rules survived the v1.0 recorte (the delivery store did not): they read the
board READ-ONLY and are the "no false listo" / "no bypass" half of the guard.
"""
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import kanban_guard as kg  # noqa: E402


def make_board(rows, links=()):
    """A minimal kanban.db: tasks(id, title, assignee, status, result) + task_links."""
    path = Path(tempfile.mkdtemp(prefix="kg-board-")) / "kanban.db"
    with sqlite3.connect(path) as c:
        c.execute("CREATE TABLE tasks (id TEXT PRIMARY KEY, title TEXT, assignee TEXT,"
                  " status TEXT, result TEXT)")
        c.executemany("INSERT INTO tasks VALUES (?,?,?,?,?)", rows)
        c.execute("CREATE TABLE task_links (parent_id TEXT, child_id TEXT)")
        c.executemany("INSERT INTO task_links VALUES (?,?)", links)
    return path


class TestKanbanLock(unittest.TestCase):
    def test_direct_db_write_and_cli_mutations_are_blocked(self):
        for cmd in ("sqlite3 ~/.hermes/kanban.db 'UPDATE tasks SET status=\"done\"'",
                    "python -c \"import sqlite3; sqlite3.connect('kanban.db')\"",
                    "hermes kanban complete t_1234",
                    "rm ~/.hermes/kanban.db"):
            self.assertTrue(kg.lock_detail("terminal", {"command": cmd}), cmd)

    def test_spoofing_the_user_is_blocked(self):
        self.assertIsNotNone(kg.lock_detail("kanban_create", {"title": "x", "pre_approved": True}))
        self.assertIsNotNone(kg.lock_detail("kanban_create", {"title": "x", "created_by": "user"}))
        self.assertIsNotNone(kg.lock_detail("terminal", {"command": "hermes kanban create --as-user"}))

    def test_card_created_already_finished_is_blocked(self):
        self.assertIsNotNone(kg.lock_detail("kanban_create", {"title": "x", "status": "done"}))
        self.assertIsNotNone(kg.lock_detail("kanban_create", {"title": "x", "result": "ok"}))

    def test_normal_calls_pass(self):
        for tool, args in (("kanban_create", {"title": "Escribir el test", "assignee": "athena"}),
                           ("read_file", {"path": "docs/notes.md"}),
                           ("terminal", {"command": "git status"}),
                           ("kanban_list", {})):
            self.assertIsNone(kg.lock_detail(tool, args), (tool, args))


class TestAssignee(unittest.TestCase):
    def test_unknown_assignee_is_refused_with_the_allowed_list(self):
        res = kg.evaluate("kanban_create", {"title": "t", "assignee": "stranger"},
                          kanban_lock=True, wait_for_god=True, assignees=["athena"])
        self.assertEqual(res["rule"], "team_assignee")
        self.assertIn("athena", res["detail"])

    def test_no_team_configured_invents_no_teammate(self):
        res = kg.evaluate("kanban_create", {"title": "t", "assignee": "athena"},
                          kanban_lock=True, wait_for_god=True, assignees=[])
        self.assertEqual(res["rule"], "team_assignee")
        self.assertIn("team.assignees", res["detail"])

    def test_configured_assignee_gets_an_idempotency_key(self):
        res = kg.evaluate("kanban_create", {"title": "Ship it", "assignee": "Athena"},
                          kanban_lock=True, wait_for_god=True, assignees=["athena"])
        self.assertIsNone(res["rule"])
        self.assertTrue(str(res["modify"]["idempotency_key"]).startswith("bca-"))

    def test_an_explicit_key_is_respected(self):
        res = kg.evaluate("kanban_create", {"title": "t", "assignee": "athena",
                                            "idempotency_key": "mine"},
                          kanban_lock=True, wait_for_god=True, assignees=["athena"])
        self.assertIsNone(res["modify"])

    def test_unassigned_card_with_no_team_is_not_background_work(self):
        res = kg.evaluate("kanban_create", {"title": "my own notes"},
                          kanban_lock=True, wait_for_god=True, assignees=[])
        self.assertEqual(res, {"rule": None, "detail": "", "modify": None})


class TestWaitForGod(unittest.TestCase):
    def test_closing_a_card_a_teammate_still_owns_is_blocked(self):
        board = make_board([("t_aaaa", "Investigar", "athena", "working", "")])
        res = kg.evaluate("kanban_complete", {"task_id": "t_aaaa"},
                          kanban_lock=True, wait_for_god=True,
                          assignees=["athena"], db_path=board)
        self.assertEqual(res["rule"], "wait_for_god")
        self.assertIn("athena", res["detail"])

    def test_closing_a_done_card_is_allowed(self):
        board = make_board([("t_bbbb", "Investigar", "athena", "done", "ok")])
        res = kg.evaluate("kanban_complete", {"task_id": "t_bbbb"},
                          kanban_lock=True, wait_for_god=True,
                          assignees=["athena"], db_path=board)
        self.assertIsNone(res["rule"])

    def test_a_parent_with_an_open_child_owned_by_a_teammate_is_blocked(self):
        board = make_board([("t_p", "Plan", "me", "working", ""),
                            ("t_c", "Sub", "athena", "working", "")],
                           links=[("t_p", "t_c")])
        res = kg.evaluate("kanban_complete", {"task_id": "t_p"},
                          kanban_lock=True, wait_for_god=True,
                          assignees=["athena"], db_path=board)
        self.assertEqual(res["rule"], "wait_for_god")
        self.assertIn("t_c", res["detail"])

    def test_the_teammates_own_worker_may_close_its_card(self):
        board = make_board([("t_cccc", "Investigar", "athena", "working", "")])
        res = kg.evaluate("kanban_complete", {"task_id": "t_cccc"},
                          kanban_lock=True, wait_for_god=True,
                          assignees=["athena"], db_path=board,
                          worker_task="t_cccc")
        self.assertIsNone(res["rule"])

    def test_a_missing_board_degrades_without_raising(self):
        res = kg.evaluate("kanban_complete", {"task_id": "t_dddd", "assignee": "athena"},
                          kanban_lock=True, wait_for_god=True,
                          assignees=["athena"], db_path=Path(tempfile.gettempdir()) / "nope.db")
        self.assertEqual(res["rule"], "wait_for_god")

    def test_the_rule_can_be_turned_off(self):
        board = make_board([("t_eeee", "Investigar", "athena", "working", "")])
        res = kg.evaluate("kanban_complete", {"task_id": "t_eeee"},
                          kanban_lock=True, wait_for_god=False,
                          assignees=["athena"], db_path=board)
        self.assertIsNone(res["rule"])


if __name__ == "__main__":
    unittest.main()
