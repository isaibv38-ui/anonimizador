"""Synthetic masking and encrypted recovery tests; no spaCy model required."""

from copy import deepcopy
from types import SimpleNamespace
import unittest

from extractor_sinavid.privacy import Anonimizador, create_recovery, restore_document


def fake_nlp(text):
    """A deterministic multi-word person entity without downloading a model."""
    name = "Eva del Río"
    if name not in text:
        return SimpleNamespace(ents=[])
    start = text.index(name)
    return SimpleNamespace(
        ents=[SimpleNamespace(start_char=start, end_char=start + len(name), label_="PER")]
    )


def make_line(parts):
    return {
        "line": 0,
        "text": " ".join(parts),
        "bbox": {"x0": 0.0, "y0": 10.0, "x1": 250.0, "y1": 25.0},
        "word_count": len(parts),
        "words": [
            {
                "word": index,
                "text": part,
                "x0": index * 50.0,
                "y0": 10.0,
                "x1": index * 50.0 + 45.0,
                "y1": 25.0,
                "width": 45.0,
                "height": 15.0,
            }
            for index, part in enumerate(parts)
        ],
    }


class MaskingTest(unittest.TestCase):
    def test_unlabelled_identifiers_are_masked(self):
        identifiers = [
            "AAAA900101HDFBBB09",  # fictitious CURP
            "AAA900101AA1",       # fictitious RFC
            "AAAA900101AA1",      # fictitious individual RFC
            "persona@example.com",
            "123456789012345678",  # CLABE-shaped text
            "12345678901",         # NSS-shaped text
        ]
        for value in identifiers:
            with self.subTest(value=value):
                text = f"Dato {value} fin"
                self.assertEqual(Anonimizador().walk(text), f"Dato {'X' * len(value)} fin")

    def test_labels_normalize_accents_and_underscores(self):
        original = {
            "NOMBRE_COMPLETO": "Eva del Río",
            "Teléfono": "55 5555 5555",
            "NÚMERO_DE_EMPLEADO": 123,
            "correos": [{"email": "persona@example.com"}],
            "nombre_del_archivo": "persona.pdf",
        }
        result = Anonimizador().walk(original)
        self.assertEqual(result["NOMBRE_COMPLETO"], "XXX XXX XXX")
        self.assertEqual(result["Teléfono"], "XX XXXX XXXX")
        self.assertEqual(result["NÚMERO_DE_EMPLEADO"], "XXX")
        self.assertEqual(result["correos"][0]["email"], "X" * len("persona@example.com"))
        self.assertEqual(result["nombre_del_archivo"], "X" * len("persona.pdf"))

    def test_numeric_and_boolean_nonpersonal_values_remain_unchanged(self):
        original = {"salario": 123.45, "page": 3, "activo": True, "opcional": None, "telefono": False}
        self.assertEqual(Anonimizador().walk(original), original)

    def test_list_values_in_a_personal_field_are_masked(self):
        self.assertEqual(Anonimizador().walk({"nombre": ["Eva", "María"]}), {"nombre": ["XXX", "XXXXX"]})

    def test_multiline_labels_preserve_whitespace(self):
        text = "Nombre: Eva del Río\nDomicilio: Calle Ficticia 123; saldo: 12.50"
        result = Anonimizador().mask(text)
        self.assertEqual(result, "Nombre: XXX XXX XXX\nDomicilio: XXXXX XXXXXXXX XXX; saldo: 12.50")
        self.assertEqual(len(result), len(text))

    def test_ner_finds_a_name_without_a_field_label(self):
        text = "Trabaja Eva del Río en una institución."
        result = Anonimizador(fake_nlp).walk(text)
        self.assertEqual(result, "Trabaja XXX XXX XXX en una institución.")

    def test_overlapping_label_and_ner_are_counted_once(self):
        service = Anonimizador(fake_nlp)
        self.assertEqual(service.mask("Nombre: Eva del Río"), "Nombre: XXX XXX XXX")
        self.assertEqual(service.count, 1)

    def test_word_line_and_block_text_remain_consistent(self):
        line = make_line(["Eva", "del", "Río", "trabaja"])
        original = {"pages": [{"blocks": [{"block": 0, "text": line["text"], "lines": [line]}]}]}
        before = deepcopy(original)
        result = Anonimizador(fake_nlp).walk(original)
        block = result["pages"][0]["blocks"][0]
        edited = block["lines"][0]
        self.assertEqual(edited["text"], "XXX XXX XXX trabaja")
        self.assertEqual(edited["text"], " ".join(word["text"] for word in edited["words"]))
        self.assertEqual(block["text"], edited["text"])
        self.assertEqual(edited["bbox"], line["bbox"])
        for old, new in zip(line["words"], edited["words"]):
            self.assertEqual(len(old["text"]), len(new["text"]))
            self.assertEqual(
                {key: value for key, value in old.items() if key != "text"},
                {key: value for key, value in new.items() if key != "text"},
            )
        self.assertEqual(original, before)

    def test_empty_arrays_do_not_discard_text(self):
        for array_name in ("words", "lines", "blocks"):
            with self.subTest(array_name=array_name):
                result = Anonimizador().walk({array_name: [], "text": "Nombre: Eva del Río"})
                self.assertEqual(result, {array_name: [], "text": "Nombre: XXX XXX XXX"})

    def test_page_text_reuses_line_detections_when_ner_depends_on_context(self):
        def contextual_nlp(text):
            # Simulate a model finding a person on its own line, but missing
            # that same entity when the whole page is presented as context.
            return SimpleNamespace(ents=[]) if "\n" in text else fake_nlp(text)

        lines = [make_line(["Eva", "del", "Río", "trabaja"]), make_line(["Resumen", "del", "documento"])]
        page = {
            "page": 1,
            "width": 600.0,
            "height": 800.0,
            "rotation": 0,
            "text": "\n".join(line["text"] for line in lines),
            "blocks": [
                {"block": index, "bbox": line["bbox"], "text": line["text"], "lines": [line]}
                for index, line in enumerate(lines)
            ],
        }
        original = {"pages": [page]}
        before = deepcopy(original)
        result = Anonimizador(contextual_nlp).walk(original)["pages"][0]
        self.assertEqual(result["text"], "XXX XXX XXX trabaja\nResumen del documento")
        self.assertEqual(result["text"], "\n".join(block["text"] for block in result["blocks"]))
        self.assertNotIn("Eva", result["text"])
        for block in result["blocks"]:
            self.assertEqual(block["text"], "\n".join(line["text"] for line in block["lines"]))
            for line in block["lines"]:
                self.assertEqual(line["text"], " ".join(word["text"] for word in line["words"]))
        self.assertEqual(result["blocks"][0]["bbox"], page["blocks"][0]["bbox"])
        self.assertEqual((result["width"], result["height"], result["rotation"]), (600.0, 800.0, 0))
        self.assertEqual(original, before)


class RecoveryTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.original = {
            "nombre": "Eva del Río",
            "numero_de_empleado": 123456,
            "salario": 123.45,
            "activo": True,
            "faltante": None,
            "notas": ["texto\ncon salto", "Ñandú 🐦", {"nombre": "Persona de Prueba"}],
            "line": make_line(["Nombre:", "Eva", "del", "Río"]),
        }
        cls.masked = Anonimizador(fake_nlp).walk(cls.original)
        cls.password = "frase de prueba única y larga"
        cls.recovery = create_recovery(cls.original, cls.masked, cls.password)

    def test_roundtrip_recovers_original_values_types_and_structure(self):
        before = deepcopy(self.masked)
        result = restore_document(self.masked, self.recovery, self.password)
        self.assertEqual(result, self.original)
        self.assertIs(type(result["numero_de_empleado"]), int)
        self.assertIs(type(result["salario"]), float)
        self.assertIs(type(result["activo"]), bool)
        self.assertEqual(self.masked, before)

    def test_ciphertext_contains_no_plaintext_personal_values(self):
        self.assertNotIn(b"Persona de Prueba", self.recovery)
        self.assertNotIn("Eva del Río".encode(), self.recovery)
        self.assertNotIn(b'"original"', self.recovery)

    def test_repeated_encryption_uses_distinct_random_salts(self):
        another = create_recovery(self.original, self.masked, self.password)
        self.assertNotEqual(another, self.recovery)
        self.assertNotEqual(another.split(b"\n")[1], self.recovery.split(b"\n")[1])

    def test_reformatted_json_and_key_order_still_restore(self):
        reordered = dict(reversed(list(self.masked.items())))
        self.assertEqual(restore_document(reordered, self.recovery, self.password), self.original)

    def test_wrong_password_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "Contraseña incorrecta"):
            restore_document(self.masked, self.recovery, "contraseña incorrecta")

    def test_tampered_token_is_rejected(self):
        header, salt, token = self.recovery.split(b"\n", 2)
        index = len(token) // 2
        replacement = b"A" if token[index : index + 1] != b"A" else b"B"
        tampered = b"\n".join((header, salt, token[:index] + replacement + token[index + 1 :]))
        with self.assertRaisesRegex(ValueError, "alterado"):
            restore_document(self.masked, tampered, self.password)

    def test_wrong_masked_document_is_rejected(self):
        changed = deepcopy(self.masked)
        changed["salario"] = 999.0
        with self.assertRaisesRegex(ValueError, "no corresponde"):
            restore_document(changed, self.recovery, self.password)

    def test_empty_password_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "vacía"):
            create_recovery(self.original, self.masked, "")
        with self.assertRaisesRegex(ValueError, "vacía"):
            restore_document(self.masked, self.recovery, "")

    def test_malformed_recovery_files_are_rejected(self):
        for value in (b"not a recovery", b"SINAVID-RECOVERY-2\nAAAA\nxxxx", b"SINAVID-RECOVERY-1\n!!\nxxxx"):
            with self.subTest(value=value):
                with self.assertRaisesRegex(ValueError, "Formato"):
                    restore_document(self.masked, value, self.password)

    def test_non_json_numbers_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "JSON válidos"):
            create_recovery({"valor": float("nan")}, self.masked, self.password)


if __name__ == "__main__":
    unittest.main()
