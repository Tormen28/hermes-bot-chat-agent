"""Enrolamiento: la llave que enciende el bus del Panteón.

`ui_meta['hermes-bots']` en profile.yaml es la condición que `bots/roster_probe.py`
(`is_bot_mode_managed`) exige para darle a un perfil el roster y la tool `message_agent`.

El plugin NO escribe ese archivo: el core es su dueño (`profiles.configure`, con lock,
revisión por clave y escritura atómica). El plugin encola la intención y la mitad
Desktop la aplica; sin Desktop, le dice al usuario qué hacer. Estos tests fijan ese
contrato: nada de escrituras directas, nombres validados, estados correctos.
"""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import panteon  # noqa: E402

ORIGINAL = "description: test\ndescription_auto: false\n"


def write_profile(home: Path, name: str, body: str = ORIGINAL) -> Path:
    d = home / "profiles" / name
    d.mkdir(parents=True, exist_ok=True)
    p = d / "profile.yaml"
    p.write_text(body, encoding="utf-8")
    return p


class EnrolQueueTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name)
        self.desktop = mock.patch("desktop_queue.desktop_ready", return_value=True)
        self.enqueue = mock.patch("desktop_queue.enqueue_meta")
        self.pending = mock.patch("desktop_queue.pending_requests", return_value=[])
        self.desktop.start()
        self.enqueue_mock = self.enqueue.start()
        self.pending_mock = self.pending.start()

    def tearDown(self):
        self.pending.stop()
        self.enqueue.stop()
        self.desktop.stop()
        self.tmp.cleanup()

    def test_enrol_queues_the_marker(self):
        write_profile(self.home, "dike")
        self.assertEqual(panteon.core_enrol("dike", home=self.home), "requested")
        self.enqueue_mock.assert_called_once()
        name, ui_meta = self.enqueue_mock.call_args[0]
        self.assertEqual(name, "dike")
        self.assertEqual(ui_meta["hermes-bots"]["title"], "Dike")
        self.assertIn("shape", ui_meta["hermes-bots"])
        self.assertIn("color", ui_meta["hermes-bots"])

    def test_enrol_never_writes_profile_yaml(self):
        p = write_profile(self.home, "dike")
        panteon.core_enrol("dike", home=self.home)
        self.assertEqual(p.read_text(encoding="utf-8"), ORIGINAL,
                         "the core owns profile.yaml; the plugin must not write it")
        self.assertFalse((p.parent / (p.name + ".bak-enrol")).exists())

    def test_enrol_already_on(self):
        write_profile(self.home, "dike",
                      "ui_meta:\n  hermes-bots:\n    title: Dike\n    shape: circle\n")
        self.assertEqual(panteon.core_enrol("dike", home=self.home), "already")
        self.enqueue_mock.assert_not_called()

    def test_enrol_missing_profile(self):
        self.assertEqual(panteon.core_enrol("nadie", home=self.home), "missing")
        self.assertFalse((self.home / "profiles" / "nadie").exists())

    def test_enrol_rejects_path_traversal(self):
        for bad in ("../../etc", "dike/../apollo", "..", "", "dike:x",
                    "a" * 65, "dike\\apollo", "../default"):
            self.assertEqual(panteon.core_enrol(bad, home=self.home), "invalid", bad)
        self.enqueue_mock.assert_not_called()

    def test_enrol_default_lives_at_the_root(self):
        (self.home / "profile.yaml").write_text(ORIGINAL, encoding="utf-8")
        self.assertEqual(panteon.core_enrol("default", home=self.home), "requested")
        self.assertEqual(self.enqueue_mock.call_args[0][0], "default")

    def test_unenrol_queues_a_null_to_remove_the_key(self):
        write_profile(self.home, "dike", "ui_meta:\n  hermes-bots:\n    title: Dike\n")
        self.assertEqual(panteon.core_unenrol("dike", home=self.home), "requested")
        name, ui_meta = self.enqueue_mock.call_args[0]
        self.assertEqual(name, "dike")
        self.assertIsNone(ui_meta["hermes-bots"], "profiles.configure removes the key on null")

    def test_unenrol_absent(self):
        write_profile(self.home, "dike")
        self.assertEqual(panteon.core_unenrol("dike", home=self.home), "absent")
        self.enqueue_mock.assert_not_called()

    def test_unenrol_cancels_an_enrol_that_has_not_landed_yet(self):
        write_profile(self.home, "dike")
        self.pending_mock.return_value = [{"id": "r1", "kind": "ui_meta", "name": "dike"}]
        self.assertEqual(panteon.core_unenrol("dike", home=self.home), "requested",
                         "a queued enrol must be cancelled, not ignored")
        self.assertIsNone(self.enqueue_mock.call_args[0][1]["hermes-bots"])


class WithoutDesktopTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_enrol_without_desktop_prints_the_step(self):
        write_profile(self.home, "dike")
        with mock.patch("desktop_queue.desktop_ready", return_value=False):
            self.assertEqual(panteon.core_enrol("dike", home=self.home), "manual")
        self.assertEqual(
            (self.home / "profiles" / "dike" / "profile.yaml").read_text(encoding="utf-8"),
            ORIGINAL)

    def test_unenrol_without_desktop_prints_the_step(self):
        write_profile(self.home, "dike", "ui_meta:\n  hermes-bots:\n    title: Dike\n")
        with mock.patch("desktop_queue.desktop_ready", return_value=False):
            self.assertEqual(panteon.core_unenrol("dike", home=self.home), "manual")


class BusTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_bus_lists_who_is_on_and_who_is_off(self):
        write_profile(self.home, "dike", "ui_meta:\n  hermes-bots:\n    title: Dike\n")
        write_profile(self.home, "apollo")
        b = panteon.core_bus(home=self.home)
        self.assertEqual(b["enrolled"], ["dike"])
        self.assertEqual(b["off"], ["apollo"])
        self.assertTrue(b["bus_on"])

    def test_bus_includes_default_at_the_root(self):
        (self.home / "profile.yaml").write_text(
            "ui_meta:\n  hermes-bots:\n    title: Padre\n", encoding="utf-8")
        write_profile(self.home, "dike")
        self.assertIn("default", panteon.core_bus(home=self.home)["enrolled"])

    def test_bus_off(self):
        write_profile(self.home, "dike")
        self.assertFalse(panteon.core_bus(home=self.home)["bus_on"])

    def test_bus_ignores_deleted_profiles(self):
        write_profile(self.home, "dike")
        d = self.home / "profiles" / "dike.deleted"
        d.mkdir()
        (d / "profile.yaml").write_text("ui_meta:\n  hermes-bots:\n    title: Gone\n",
                                        encoding="utf-8")
        self.assertEqual(panteon.core_bus(home=self.home)["enrolled"], [])

    def test_bus_survives_unreadable_yaml(self):
        write_profile(self.home, "dike", "ui_meta: [unclosed\n")
        self.assertEqual(panteon.core_bus(home=self.home)["off"], ["dike"],
                         "a broken file must not take status down")


if __name__ == "__main__":
    unittest.main()
