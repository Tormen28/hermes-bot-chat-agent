"""Per-turn SQLite connection scope (latency fix): behaviour and the regression guard.

The latency regression is guarded by COUNTING connections per ``pre_llm_call`` instead of
timing it: wall-clock budgets depend on the machine (the old code took ~11 ms on Linux and
~108 ms on a quiet Windows PC for the same 18 connect/close cycles), the connection count
does not.
"""
import sqlite3
import sys
import tempfile
import threading
import unittest
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
_TESTS = Path(__file__).resolve().parent
if str(_TESTS) not in sys.path:
    sys.path.insert(0, str(_TESTS))

import dbscope  # noqa: E402


def _connect(path, factory):
    kw = {"factory": factory} if factory is not None else {}
    return sqlite3.connect(path, isolation_level=None, **kw)


class TestScope(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="dbscope-")
        self.db = Path(self.tmp) / "a.db"

    def test_outside_a_scope_close_really_closes(self):
        conn = dbscope.open_conn(self.db, _connect)
        conn.close()
        with self.assertRaises(sqlite3.ProgrammingError):
            conn.execute("select 1")

    def test_inside_a_scope_one_connection_per_file_and_close_is_a_noop(self):
        with dbscope.turn_scope():
            a = dbscope.open_conn(self.db, _connect)
            a.close()
            b = dbscope.open_conn(self.db, _connect)
            self.assertIs(a, b)
            self.assertEqual(b.execute("select 1").fetchone()[0], 1)
            other = dbscope.open_conn(Path(self.tmp) / "b.db", _connect)
            self.assertIsNot(a, other)
        with self.assertRaises(sqlite3.ProgrammingError):
            a.execute("select 1")  # really closed when the scope ended
        self.assertFalse(dbscope.active())

    def test_setup_runs_once_per_scope_connection(self):
        calls = []
        with dbscope.turn_scope():
            for _ in range(3):
                dbscope.open_conn(self.db, _connect, lambda c: calls.append(1))
        self.assertEqual(len(calls), 1)

    def test_failed_operation_does_not_leak_its_transaction(self):
        with dbscope.turn_scope():
            c = dbscope.open_conn(self.db, _connect)
            c.execute("create table t (x)")
            c.execute("BEGIN IMMEDIATE")
            c.execute("insert into t values (1)")
            c.close()  # what an operation's ``finally`` does after an error
            self.assertFalse(c.in_transaction)
            self.assertEqual(c.execute("select count(*) from t").fetchone()[0], 0)

    def test_scope_ends_even_when_the_block_raises(self):
        with self.assertRaises(RuntimeError):
            with dbscope.turn_scope():
                c = dbscope.open_conn(self.db, _connect)
                raise RuntimeError("boom")
        self.assertFalse(dbscope.active())
        with self.assertRaises(sqlite3.ProgrammingError):
            c.execute("select 1")

    def test_nested_scope_is_owned_by_the_outermost(self):
        with dbscope.turn_scope():
            a = dbscope.open_conn(self.db, _connect)
            with dbscope.turn_scope():
                self.assertIs(dbscope.open_conn(self.db, _connect), a)
            self.assertEqual(a.execute("select 1").fetchone()[0], 1)  # inner exit did not close it

    def test_scope_is_thread_local(self):
        seen = {}
        with dbscope.turn_scope():
            main_conn = dbscope.open_conn(self.db, _connect)

            def other():
                seen["active"] = dbscope.active()
                c = dbscope.open_conn(self.db, _connect)
                seen["same"] = c is main_conn
                c.close()

            t = threading.Thread(target=other)
            t.start()
            t.join()
        self.assertEqual(seen, {"active": False, "same": False})

    def test_failed_setup_leaves_nothing_cached(self):
        def bad(conn):
            raise sqlite3.OperationalError("database is locked")
        with dbscope.turn_scope():
            with self.assertRaises(sqlite3.OperationalError):
                dbscope.open_conn(self.db, _connect, bad)
            self.assertFalse(dbscope.has_conn(self.db))
            self.assertIsNotNone(dbscope.open_conn(self.db, _connect))


