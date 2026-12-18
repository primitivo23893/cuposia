import unittest

from filters import debe_notificar_usuario
from ui.texts import texto_alerta


def _perfil_base():
    return {
        "activo": True,
        "pausado": False,
        "materias": ["IL350", "I7022"],
        "nrcs_favoritos": {"IL350": ["111111"]},
        "nrcs_prioridad": {"IL350": ["111111"]},
        "nrcs_ignorados": ["333333"],
    }


def _curso(nrc="111111"):
    return {
        "nrc": nrc,
        "clave": "IL350",
        "materia": "SISTEMAS OPERATIVOS",
        "seccion": "D01",
        "cr": "8",
        "cup": "40",
        "disponibles": "0",
        "horario": "0900-1055-Lunes-DEDX-A01",
        "profesor": "PEREZ LOPEZ, JUAN",
    }


class TestFilters(unittest.TestCase):
    def test_prioridad_solo_afecta_su_materia(self):
        perfil = _perfil_base()
        debe_otro, _ = debe_notificar_usuario(perfil, "IL350", "222222", "LIBERADO")
        self.assertFalse(debe_otro)

        debe_otra_mat, _ = debe_notificar_usuario(perfil, "I7022", "444444", "LIBERADO")
        self.assertTrue(debe_otra_mat)

    def test_favorito_destaca_sin_filtrar(self):
        perfil = _perfil_base()
        perfil["nrcs_prioridad"] = {}
        debe_fav, es_fav = debe_notificar_usuario(perfil, "IL350", "111111", "LIBERADO")
        debe_norm, es_fav_norm = debe_notificar_usuario(perfil, "IL350", "222222", "LIBERADO")
        self.assertTrue(debe_fav and es_fav)
        self.assertTrue(debe_norm and not es_fav_norm)

    def test_nueva_seccion_ignora_filtros(self):
        perfil = _perfil_base()
        debe, _ = debe_notificar_usuario(perfil, "IL350", "999999", "NUEVA_SECCION")
        self.assertTrue(debe)

    def test_favorito_agotado_suena_y_tiene_tono_triste(self):
        msg_fav, silent_fav, effect_fav = texto_alerta("IL350", "111111", _curso(), "AGOTADO", True)
        self.assertFalse(silent_fav)
        self.assertIsNone(effect_fav)
        self.assertIn("⭐ CUPO AGOTADO", msg_fav)
        self.assertIn("mala suerte", msg_fav.lower())

        msg_norm, silent_norm, _ = texto_alerta("IL350", "222222", _curso("222222"), "AGOTADO", False)
        self.assertTrue(silent_norm)
        self.assertNotIn("⭐", msg_norm)


if __name__ == "__main__":
    unittest.main()
