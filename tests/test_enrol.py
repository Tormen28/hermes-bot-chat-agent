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


class HandleTests(unittest.TestCase):
    """Los estados nuevos del comando: encolado, manual, inválido, ausente."""

    def test_enrol_without_confirm_does_not_queue(self):
        with mock.patch.object(panteon, "core_enrol") as enrol:
            out = panteon.handle("enrol hephaestus", lang="es")
        enrol.assert_not_called()
        self.assertIn("confirm", out.lower())
        self.assertIn("hephaestus", out)

    def test_confirm_says_queued_not_restart(self):
        with mock.patch.object(panteon, "core_enrol", return_value="requested"):
            out = panteon.handle("enrol hephaestus confirm", lang="es")
        self.assertIn("Encolado", out)
        self.assertIn("Desktop", out)
        self.assertNotIn("Reinicia", out)

    def test_manual_state_is_rendered(self):
        with mock.patch.object(panteon, "core_enrol", return_value="manual"):
            self.assertIn("Bots panel", panteon.handle("enrol dike confirm", lang="en"))

    def test_invalid_state_is_rendered(self):
        with mock.patch.object(panteon, "core_enrol", return_value="invalid"):
            self.assertIn("Invalid profile name", panteon.handle("enrol x confirm", lang="en"))

    def test_missing_is_rendered_without_restart_hint(self):
        with mock.patch.object(panteon, "core_enrol", return_value="missing"):
            out = panteon.handle("enrol fantasma confirm", lang="en")
        self.assertIn("No such profile", out)
        self.assertNotIn("Restart", out)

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
            self.assertIn("OFF", panteon.handle("status", lang="en"))

    def test_usage_without_names(self):
        self.assertIn("Usage", panteon.handle("enrol", lang="en"))


if __name__ == "__main__":
    unittest.main()
