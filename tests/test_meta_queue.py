"""La cola de ui_meta: estado deseado, no comandos.

``enrol`` y ``unenrol`` escriben la misma clave. Si se encolaran uno detrás de otro,
un unenrol nuevo podría aterrizar como «encendido» porque la petición vieja seguía
pendiente. La cola guarda el estado *deseado*: la última gana y las anteriores se
marcan ``superseded``.
"""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import desktop_queue  # noqa: E402


class MetaQueueTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "state.json"

    def tearDown(self):
        self.tmp.cleanup()

    def test_enqueue_meta_is_pending_and_typed(self):
        req = desktop_queue.enqueue_meta("dike", {"hermes-bots": {"title": "Dike"}}, path=self.path)
        self.assertEqual(req["kind"], "ui_meta")
        pending = desktop_queue.pending_requests(path=self.path)
        self.assertEqual(len(pending), 1)
        self.assertEqual(pending[0]["kind"], "ui_meta")
        self.assertEqual(pending[0]["name"], "dike")
        self.assertEqual(pending[0]["ui_meta"]["hermes-bots"]["title"], "Dike")

    def test_a_newer_unenrol_supersedes_a_pending_enrol(self):
        first = desktop_queue.enqueue_meta("dike", {"hermes-bots": {"title": "Dike"}}, path=self.path)
        second = desktop_queue.enqueue_meta("dike", {"hermes-bots": None}, path=self.path)
        pending = desktop_queue.pending_requests(path=self.path)
        self.assertEqual([r["id"] for r in pending], [second["id"]],
                         "only the newest intent may stay pending")
        self.assertIsNone(pending[0]["ui_meta"]["hermes-bots"])
        states = {r["id"]: r["status"] for r in desktop_queue.load_state(self.path)["requests"]}
        self.assertEqual(states[first["id"]], "superseded")

    def test_other_profiles_are_not_touched(self):
        desktop_queue.enqueue_meta("dike", {"hermes-bots": None}, path=self.path)
        desktop_queue.enqueue_meta("apollo", {"hermes-bots": {"title": "Apollo"}}, path=self.path)
        self.assertEqual(sorted(r["name"] for r in desktop_queue.pending_requests(path=self.path)),
                         ["apollo", "dike"])

    def test_profile_creation_keeps_its_own_kind(self):
        desktop_queue.enqueue_request("athena", "athena-x", path=self.path)
        pending = desktop_queue.pending_requests(path=self.path)
        self.assertEqual(pending[0]["kind"], "create")

    def test_legacy_entries_without_kind_read_as_create(self):
        desktop_queue.save_state({"requests": [
            {"id": "old1", "name": "dike", "status": "pending", "ts": 9e9}]}, self.path)
        self.assertEqual(desktop_queue.pending_requests(path=self.path)[0]["kind"], "create")


if __name__ == "__main__":
    unittest.main()
