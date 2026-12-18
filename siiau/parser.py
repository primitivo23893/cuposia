from typing import Any

from bs4 import BeautifulSoup


def parse_dias(dias_str: str) -> str:
    mapa = {
        "L": "Lunes",
        "M": "Martes",
        "I": "Miercoles",
        "J": "Jueves",
        "V": "Viernes",
        "S": "Sabado",
    }
    encontrados = []
    for char in dias_str.upper():
        if char in mapa:
            encontrados.append(mapa[char])
    return "-".join(encontrados) if encontrados else dias_str


def parse_course_data(soup: BeautifulSoup) -> list[dict[str, Any]]:
    """Parser original de SIIAU conservado intacto."""
    courses_on_page: list[dict[str, Any]] = []
    main_table = soup.find("table", {"border": "1", "cellspacing": "0", "cellpadding": "0"})
    if not main_table:
        return []

    for row in main_table.find_all("tr", recursive=False)[2:]:
        cells = row.find_all("td", recursive=False)
        if len(cells) < 9:
            continue

        nrc = cells[0].get_text(strip=True)
        clave = cells[1].get_text(strip=True)
        materia = cells[2].get_text(strip=True)
        seccion = cells[3].get_text(strip=True)
        cr = cells[4].get_text(strip=True)
        cup = cells[5].get_text(strip=True)
        disponibles = cells[6].get_text(strip=True)

        schedule_info = []
        schedule_table = cells[7].find("table")
        if schedule_table:
            for schedule_row in schedule_table.find_all("tr"):
                schedule_cells = schedule_row.find_all("td")
                if len(schedule_cells) == 6:
                    horas = schedule_cells[1].get_text(strip=True)
                    dias = schedule_cells[2].get_text(strip=True)
                    edificio = schedule_cells[3].get_text(strip=True)
                    aula = schedule_cells[4].get_text(strip=True)
                    if dias != ".":
                        dias_traducidos = parse_dias(dias)
                        schedule_info.append(f"{horas}-{dias_traducidos}-{edificio}-{aula}")

        horarios_str = ", ".join(schedule_info) if schedule_info else "SIN HORARIO"

        professors = []
        prof_table = cells[8].find("table")
        if prof_table:
            for prof_row in prof_table.find_all("tr"):
                prof_cells = prof_row.find_all("td")
                if len(prof_cells) >= 2:
                    prof_name = prof_cells[1].get_text(strip=True)
                    if prof_name and prof_name not in professors:
                        professors.append(prof_name)
        else:
            prof_text = cells[8].get_text(strip=True)
            if prof_text:
                professors.append(prof_text)

        profesores_str = ", ".join(professors) if professors else "SIN PROFESOR ASIGNADO"

        courses_on_page.append(
            {
                "nrc": nrc,
                "clave": clave,
                "materia": materia,
                "seccion": seccion,
                "cr": cr,
                "cup": cup,
                "disponibles": disponibles,
                "profesor": profesores_str,
                "horario": horarios_str,
            }
        )
    return courses_on_page
