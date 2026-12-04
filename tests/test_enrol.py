"""Enrolamiento: la llave que enciende el bus del Panteón.

`ui_meta['hermes-bots']` en profile.yaml es la condición que `bots/roster_probe.py`
(`is_bot_mode_managed`) exige para darle a un perfil el roster y la tool `message_agent`.
Estos tests cubren la escritura, la idempotencia, la retirada y que nunca toque otro perfil.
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

try:
    import yaml
except Exception:  # pragma: no cover - core always ships one
    yaml = None


def write_profile(home: Path, name: str, body: str = "description: test\ndescription_auto: false\n") -> Path:
    d = home / "profiles" / name
    d.mkdir(parents=True, exist_ok=True)
    p = d / "profile.yaml"
    p.write_text(body, encoding="utf-8")
    return p


def read(p: Path) -> dict:
    if yaml is None:  # pragma: no cover - the whole class is skipped then
        return {}
    return yaml.safe_load(p.read_text(encoding="utf-8")) or {}


@unittest.skipIf(yaml is None, "no yaml available")
class EnrolTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_enrol_writes_the_marker_and_keeps_the_rest(self):
        p = write_profile(self.home, "dike")
        self.assertEqual(panteon.core_enrol("dike", home=self.home), "enrolled")
        data = read(p)
        self.assertEqual(data["ui_meta"]["hermes-bots"]["title"], "Dike")
        self.assertIn("shape", data["ui_meta"]["hermes-bots"])
        self.assertEqual(data["description"], "test")

    def test_enrol_is_idempotent(self):
        write_profile(self.home, "dike")
        self.assertEqual(panteon.core_enrol("dike", home=self.home), "enrolled")
        self.assertEqual(panteon.core_enrol("dike", home=self.home), "already")

    def test_enrol_missing_profile(self):
        self.assertEqual(panteon.core_enrol("nadie", home=self.home), "missing")
        self.assertFalse((self.home / "profiles" / "nadie").exists())

    def test_enrol_leaves_a_backup(self):
        p = write_profile(self.home, "dike")
        panteon.core_enrol("dike", home=self.home)
        self.assertTrue(p.with_name(p.name + ".bak-enrol").is_file())

    def test_unenrol_removes_only_our_key(self):
        write_profile(self.home, "dike",
                      "description: test\nui_meta:\n  other: 1\n  hermes-bots:\n    title: Dike\n")
        p = self.home / "profiles" / "dike" / "profile.yaml"
        self.assertEqual(panteon.core_unenrol("dike", home=self.home), "removed")
        data = read(p)
        self.assertEqual(data["ui_meta"], {"other": 1})
        self.assertNotIn("hermes-bots", data["ui_meta"])

    def test_unenrol_absent(self):
        write_profile(self.home, "dike")
        self.assertEqual(panteon.core_unenrol("dike", home=self.home), "absent")

    def test_bus_lists_who_is_on_and_who_is_off(self):
        write_profile(self.home, "dike")
        write_profile(self.home, "apollo")
        panteon.core_enrol("dike", home=self.home)
        b = panteon.core_bus(home=self.home)
        self.assertEqual(b["enrolled"], ["dike"])
        self.assertEqual(b["off"], ["apollo"])
        self.assertTrue(b["bus_on"])

    def test_bus_off(self):
        write_profile(self.home, "dike")
        b = panteon.core_bus(home=self.home)
        self.assertFalse(b["bus_on"])

    def test_enrol_ignores_deleted_profiles_dir(self):
        write_profile(self.home, "dike")
        d = self.home / "profiles" / "dike.deleted"
        d.mkdir()
        (d / "profile.yaml").write_text("ui_meta:\n  hermes-bots:\n    title: Gone\n", encoding="utf-8")
        b = panteon.core_bus(home=self.home)
        self.assertEqual(b["enrolled"], [])


class HandleTests(unittest.TestCase):
    def test_enrol_without_confirm_does_not_write(self):
        with mock.patch.object(panteon, "core_enrol") as enrol:
            out = panteon.handle("enrol hephaestus", lang="es")
        enrol.assert_not_called()
        self.assertIn("confirm", out.lower())
        self.assertIn("hephaestus", out)

    def test_enrol_with_confirm_calls_the_writer(self):
        with mock.patch.object(panteon, "core_enrol", return_value="enrolled") as enrol:
            out = panteon.handle("enrol hephaestus confirm", lang="es")
        enrol.assert_called_once_with("hephaestus")
        self.assertIn("enrolled", out)

    def test_enrol_reports_missing(self):
        with mock.patch.object(panteon, "core_enrol", return_value="missing"):
            out = panteon.handle("enrol fantasma confirm", lang="en")
        self.assertIn("missing", out)
        self.assertNotIn("Restart", out, "no restart hint when nothing changed")

    def test_enrol_asks_for_a_restart_only_when_something_changed(self):
        with mock.patch.object(panteon, "core_enrol", return_value="enrolled"):
            out = panteon.handle("enrol dike confirm", lang="en")
        self.assertIn("Restart", out)

    def test_status_shows_the_bus(self):
        with mock.patch.object(panteon, "core_bus",
                               return_value={"enrolled": ["dike"], "off": ["apollo"], "bus_on": True}):
            out = panteon.handle("status", lang="es")
        self.assertIn("ENCENDIDO", out)
        self.assertIn("dike", out)
        self.assertIn("apollo", out)

    def test_status_off(self):
        with mock.patch.object(panteon, "core_bus",
                               return_value={"enrolled": [], "off": ["apollo"], "bus_on": False}):
            out = panteon.handle("status", lang="en")
        self.assertIn("OFF", out)

    def test_usage_without_names(self):
        out = panteon.handle("enrol", lang="en")
        self.assertIn("Usage", out)


if __name__ == "__main__":
    unittest.main()
