import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from extractor_sinavid.nlp import DEFAULT_SPACY_MODEL, load_nlp
from extractor_sinavid.privacy_cli import _write_new, main


class PrivacyCliTest(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.root = Path(self.folder.name)
        self.source = self.root / "entrada.json"
        self.original = {"nombre": "Persona de Prueba", "nss": 12345678901, "total": 8, "activo": True}
        self.source.write_text(json.dumps(self.original), encoding="utf-8")
        self.masked = self.root / "salida.json"
        self.recovery = self.masked.with_suffix(".recuperacion.enc")

    def run_cli(self, *args, passwords=()):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            with patch("extractor_sinavid.privacy_cli.getpass.getpass", side_effect=passwords):
                code = main([str(arg) for arg in args])
        return code, out.getvalue(), err.getvalue()

    def test_mask_and_restore_files_without_spacy(self):
        with patch("extractor_sinavid.privacy_cli.load_nlp", side_effect=AssertionError("No debe cargar spaCy")):
            code, out, err = self.run_cli(
                self.source, "--solo-reglas", "--output", self.masked, "--reversible",
                passwords=["contraseña de prueba", "contraseña de prueba"],
            )
            self.assertEqual(code, 0, err)
            self.assertTrue(self.recovery.is_file())
            self.assertNotIn("Persona de Prueba", out)
            self.assertNotIn("contraseña de prueba", out)
            self.assertEqual(json.loads(self.source.read_text()), self.original)
            self.assertNotEqual(json.loads(self.masked.read_text())["nombre"], self.original["nombre"])
            restored = self.root / "restaurado.json"
            code, _, err = self.run_cli(
                self.masked, "--restaurar", self.recovery, "--output", restored,
                passwords=["contraseña de prueba"],
            )
            self.assertEqual(code, 0, err)
            self.assertEqual(json.loads(restored.read_text()), self.original)

    def test_wrong_password_leaves_no_restored_file(self):
        self.run_cli(self.source, "--solo-reglas", "--output", self.masked, "--reversible", passwords=["correcta", "correcta"])
        target = self.root / "restaurado.json"
        code, _, _ = self.run_cli(self.masked, "--restaurar", self.recovery, "--output", target, passwords=["incorrecta"])
        self.assertEqual(code, 1)
        self.assertFalse(target.exists())

    def test_existing_recovery_does_not_create_or_overwrite_output(self):
        self.recovery.write_bytes(b"previous recovery")
        code, _, _ = self.run_cli(self.source, "--solo-reglas", "--output", self.masked, "--reversible")
        self.assertEqual(code, 1)
        self.assertFalse(self.masked.exists())
        self.assertEqual(self.recovery.read_bytes(), b"previous recovery")

    def test_existing_output_is_preserved(self):
        self.masked.write_bytes(b"previous output")
        code, _, _ = self.run_cli(self.source, "--solo-reglas", "--output", self.masked)
        self.assertEqual(code, 1)
        self.assertEqual(self.masked.read_bytes(), b"previous output")

    def test_input_cannot_be_output_or_recovery(self):
        before = self.source.read_bytes()
        code, _, _ = self.run_cli(self.source, "--solo-reglas", "--output", self.source)
        self.assertEqual(code, 1)
        code, _, _ = self.run_cli(
            self.source, "--solo-reglas", "--output", self.masked, "--reversible", "--recuperacion", self.source,
        )
        self.assertEqual(code, 1)
        self.assertEqual(self.source.read_bytes(), before)
        self.assertFalse(self.masked.exists())

    def test_password_confirmation_failure_creates_nothing(self):
        code, _, _ = self.run_cli(
            self.source, "--solo-reglas", "--output", self.masked, "--reversible", passwords=["uno", "dos"],
        )
        self.assertEqual(code, 1)
        self.assertFalse(self.masked.exists())
        self.assertFalse(self.recovery.exists())

    def test_bad_json_returns_error(self):
        self.source.write_text("{bad json", encoding="utf-8")
        code, _, err = self.run_cli(self.source, "--solo-reglas", "--output", self.masked)
        self.assertEqual(code, 1)
        self.assertIn("Error:", err)
        self.assertFalse(self.masked.exists())

    def test_model_error_is_actionable_and_does_not_write(self):
        with patch("extractor_sinavid.privacy_cli.load_nlp", side_effect=RuntimeError("Instala el modelo")) as loader:
            code, _, err = self.run_cli(self.source, "--output", self.masked)
        loader.assert_called_once_with(DEFAULT_SPACY_MODEL)
        self.assertEqual(code, 1)
        self.assertIn("Instala el modelo", err)
        self.assertFalse(self.masked.exists())

    def test_missing_spacy_error_explains_installation(self):
        with patch.dict("sys.modules", {"spacy": None}):
            with self.assertRaisesRegex(RuntimeError, "solo-reglas"):
                load_nlp()

    def test_disk_failure_cleans_outputs_even_when_close_also_fails(self):
        class FailingFile:
            def __init__(self, path, mode):
                self.file = open(path, mode)

            def write(self, content):
                raise OSError("disk full")

            def close(self):
                self.file.close()
                raise OSError("close also failed")

        with patch.object(Path, "open", autospec=True, side_effect=FailingFile):
            with self.assertRaisesRegex(OSError, "disk full"):
                _write_new([(self.masked, b"masked"), (self.recovery, b"encrypted")])
        self.assertFalse(self.masked.exists())
        self.assertFalse(self.recovery.exists())


if __name__ == "__main__":
    unittest.main()
