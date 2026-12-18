import unittest

from monitor import detectar_cambios_materia


def _curso(nrc="100", disp="5", cup="40", prof="PROFE A", horario="0900-1055-Lunes"):
    return {
        "nrc": nrc,
        "clave": "IL350",
        "materia": "SISTEMAS",
        "seccion": "D01",
        "cr": "8",
        "cup": cup,
        "disponibles": disp,
        "profesor": prof,
        "horario": horario,
    }


class TestMonitor(unittest.TestCase):
    def test_sobrecupo_a_disponible_dispara_liberado_con_diff(self):
        estado = {"100": {**_curso("100", disp="-2"), "disponibles_int": -2}}
        eventos, nuevo, _ = detectar_cambios_materia(estado, {}, [_curso("100", disp="1")], False)
        self.assertEqual([e["tipo"] for e in eventos], ["LIBERADO"])
        self.assertIn("Antes -2", eventos[0]["detalle_extra"])
        self.assertIn("Ahora 1", eventos[0]["detalle_extra"])
        self.assertEqual(nuevo["100"]["disponibles_int"], 1)

    def test_cupos_habilitados_cuando_sube_cup(self):
        estado = {"100": {**_curso("100", disp="0", cup="0"), "disponibles_int": 0}}
        eventos, nuevo, _ = detectar_cambios_materia(
            estado, {}, [_curso("100", disp="40", cup="40")], False
        )
        self.assertEqual([e["tipo"] for e in eventos], ["CUPOS_HABILITADOS"])
        self.assertIn("CUP 0 -&gt; 40", eventos[0]["detalle_extra"])
        self.assertEqual(nuevo["100"]["disponibles_int"], 40)

    def test_caida_brusca_exige_dos_lecturas(self):
        estado = {"100": {**_curso("100", disp="40", cup="40"), "disponibles_int": 40}}
        # Primera lectura en 0: se ignora y se marca ceros_consecutivos=1
        ev1, estado, _ = detectar_cambios_materia(estado, {}, [_curso("100", disp="0")], False)
        self.assertEqual(ev1, [])
        self.assertEqual(estado["100"]["disponibles_int"], 40)
        self.assertEqual(estado["100"]["ceros_consecutivos"], 1)

        # Segunda lectura seguida en 0: ahora si notifica AGOTADO
        ev2, estado, _ = detectar_cambios_materia(estado, {}, [_curso("100", disp="0")], False)
        self.assertEqual([e["tipo"] for e in ev2], ["AGOTADO"])
        self.assertEqual(estado["100"]["disponibles_int"], 0)

    def test_lectura_invalida_no_dispara_falso_agotado(self):
        estado = {"100": {**_curso("100", disp="5"), "disponibles_int": 5}}
        eventos, nuevo, _ = detectar_cambios_materia(estado, {}, [_curso("100", disp="N/A")], False)
        self.assertEqual(eventos, [])
        self.assertEqual(nuevo["100"]["disponibles_int"], 5)

    def test_umbrales_pocos_lugares_y_agotado(self):
        estado = {"100": {**_curso("100", disp="12"), "disponibles_int": 12}}
        ev1, estado, _ = detectar_cambios_materia(estado, {}, [_curso("100", disp="10")], False)
        self.assertEqual([e["tipo"] for e in ev1], ["POCOS_LUGARES"])

        ev2, estado, _ = detectar_cambios_materia(estado, {}, [_curso("100", disp="3")], False)
        self.assertEqual([e["tipo"] for e in ev2], ["POCOS_LUGARES"])

        ev3, estado, _ = detectar_cambios_materia(estado, {}, [_curso("100", disp="0")], False)
        self.assertEqual([e["tipo"] for e in ev3], ["AGOTADO"])

    def test_subida_cuando_ya_habia_cupo_no_notifica_liberado(self):
        estado = {"100": {**_curso("100", disp="5"), "disponibles_int": 5}}
        eventos, nuevo, _ = detectar_cambios_materia(estado, {}, [_curso("100", disp="6")], False)
        self.assertEqual(eventos, [])
        self.assertEqual(nuevo["100"]["disponibles_int"], 6)

    def test_cancelacion_requiere_dos_ausencias(self):
        estado = {
            "100": {**_curso("100", disp="5"), "disponibles_int": 5},
            "200": {**_curso("200", disp="5"), "disponibles_int": 5},
        }
        ev1, estado, aus = detectar_cambios_materia(estado, {}, [_curso("100", disp="5")], False)
        self.assertEqual(ev1, [])
        self.assertEqual(aus.get("200"), 1)

        ev2, estado, aus = detectar_cambios_materia(estado, aus, [_curso("100", disp="5")], False)
        self.assertEqual([e["tipo"] for e in ev2], ["SECCION_CANCELADA"])
        self.assertNotIn("200", estado)

    def test_cambio_profesor_y_horario(self):
        estado = {
            "100": {
                **_curso("100", disp="5", prof="PROFE A", horario="0900-1055"),
                "disponibles_int": 5,
            }
        }
        ev, _, _ = detectar_cambios_materia(
            estado, {}, [_curso("100", disp="5", prof="PROFE B", horario="1100-1255")], False
        )
        tipos = {e["tipo"] for e in ev}
        self.assertEqual(tipos, {"CAMBIO_PROFESOR", "CAMBIO_HORARIO"})


if __name__ == "__main__":
    unittest.main()
