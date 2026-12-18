import unittest
from bs4 import BeautifulSoup

from siiau.parser import parse_course_data, parse_dias

HTML_EJEMPLO = """
<html><body>
<table border="1" cellspacing="0" cellpadding="0">
  <tr><th colspan="9">Cabecera 1</th></tr>
  <tr><th>NRC</th><th>Clave</th><th>Materia</th><th>Sec</th><th>CR</th><th>CUP</th><th>DIS</th><th>Horario</th><th>Profesor</th></tr>
  <tr>
    <td>123456</td>
    <td>IL350</td>
    <td>SISTEMAS OPERATIVOS</td>
    <td>D01</td>
    <td>8</td>
    <td>40</td>
    <td>5</td>
    <td>
      <table>
        <tr><td>01</td><td>0900-1055</td><td>L . I . . .</td><td>DEDX</td><td>A01</td><td>16/01/27-30/05/27</td></tr>
      </table>
    </td>
    <td>
      <table>
        <tr><td>01</td><td>PEREZ LOPEZ, JUAN</td></tr>
      </table>
    </td>
  </tr>
  <tr>
    <td>654321</td>
    <td>IL350</td>
    <td>SISTEMAS OPERATIVOS</td>
    <td>D02</td>
    <td>8</td>
    <td>35</td>
    <td>0</td>
    <td><table><tr><td>01</td><td></td><td>.</td><td></td><td></td><td></td></tr></table></td>
    <td></td>
  </tr>
</table>
</body></html>
"""


class TestParser(unittest.TestCase):
    def test_parse_dias(self):
        self.assertEqual(parse_dias("L . I . V ."), "Lunes-Miercoles-Viernes")
        self.assertEqual(parse_dias("M J S"), "Martes-Jueves-Sabado")

    def test_parse_course_data(self):
        soup = BeautifulSoup(HTML_EJEMPLO, "html.parser")
        cursos = parse_course_data(soup)
        self.assertEqual(len(cursos), 2)

        c1 = cursos[0]
        self.assertEqual(c1["nrc"], "123456")
        self.assertEqual(c1["clave"], "IL350")
        self.assertEqual(c1["disponibles"], "5")
        self.assertIn("0900-1055-Lunes-Miercoles-DEDX-A01", c1["horario"])
        self.assertEqual(c1["profesor"], "PEREZ LOPEZ, JUAN")

        c2 = cursos[1]
        self.assertEqual(c2["horario"], "SIN HORARIO")
        self.assertEqual(c2["profesor"], "SIN PROFESOR ASIGNADO")


if __name__ == "__main__":
    unittest.main()
