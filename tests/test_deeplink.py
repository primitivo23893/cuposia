import unittest

from deeplink import construir_deeplink, parsear_claves, parsear_payload_start


class TestDeepLink(unittest.TestCase):
    def test_multi_claves_en_un_enlace(self):
        claves = ["IL350", "I7022", "CC200", "I7029", "I7030", "I7031", "I7032", "I7033"]
        url, incluidas, omitidas = construir_deeplink("cuposia_bot", "D", "202710", claves)
        self.assertEqual(incluidas, claves)
        self.assertEqual(omitidas, [])

        payload = url.split("?start=", 1)[1]
        self.assertLessEqual(len(payload), 64)

        parsed = parsear_payload_start(payload)
        self.assertEqual(parsed["cu"], "D")
        self.assertEqual(parsed["ciclo"], "202710")
        self.assertEqual(parsed["claves"], claves)

    def test_respeta_limite_64_caracteres(self):
        muchas = [f"MAT{i:03d}" for i in range(15)]
        url, incluidas, omitidas = construir_deeplink("cuposia_bot", "D", "202710", muchas)
        payload = url.split("?start=", 1)[1]
        self.assertLessEqual(len(payload), 64)
        self.assertGreater(len(incluidas), 0)
        self.assertGreater(len(omitidas), 0)

    def test_parsear_claves_multiples_separadores(self):
        self.assertEqual(parsear_claves("il350, i7022 cc200; IL350"), ["IL350", "I7022", "CC200"])


if __name__ == "__main__":
    unittest.main()
