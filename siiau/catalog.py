import json
import logging
import os
import re
from typing import Optional

import httpx
from bs4 import BeautifulSoup

from config import ARCHIVO_ALIAS_CENTROS, FORMA_CONSULTA_URL, MAX_CICLOS_MOSTRAR

logger = logging.getLogger("siiau_bot.siiau.catalog")

# Respaldo minimo si SIIAU no responde al arrancar
CICLOS_FALLBACK = {
    "202710": "2027A",
    "202620": "2026B",
    "202610": "2026A",
    "202520": "2025B",
}
CENTROS_FALLBACK = {
    "D": "C.U. DE CS. EXACTAS E ING.",
}


def _normalizar_nombre_centro(texto: str) -> str:
    limpio = texto.replace("\xa0", " ").strip().upper()
    return re.sub(r"\s+", " ", limpio)


def cargar_alias_centros(ruta: str = ARCHIVO_ALIAS_CENTROS) -> dict[str, str]:
    if not os.path.exists(ruta):
        # Intentar relativo al directorio del proyecto
        ruta_alt = os.path.join(os.path.dirname(os.path.dirname(__file__)), ruta)
        if os.path.exists(ruta_alt):
            ruta = ruta_alt
        else:
            return {}
    try:
        with open(ruta, "r", encoding="utf-8") as f:
            raw = json.load(f)
        return {
            _normalizar_nombre_centro(k): str(v).strip()
            for k, v in raw.items()
            if str(v).strip()
        }
    except Exception as e:
        logger.warning("No se pudo cargar %s: %s", ruta, e)
        return {}


def formatear_nombre_ciclo(code: str) -> Optional[str]:
    if not code or not code.isdigit() or len(code) != 6:
        return None
    year = code[:4]
    suffix = code[4:]
    if suffix == "10":
        return f"{year}A"
    if suffix == "20":
        return f"{year}B"
    if suffix == "80":
        return f"{year}V"
    return None


class CatalogoSIIAU:
    """Consulta y cachea Centros Universitarios (con alias) y los 4 ciclos mas recientes desde SIIAU."""

    def __init__(self, ruta_alias: str = ARCHIVO_ALIAS_CENTROS) -> None:
        self.ciclos: dict[str, str] = dict(CICLOS_FALLBACK)
        self.alias_centros: dict[str, str] = cargar_alias_centros(ruta_alias)
        self.centros_raw: dict[str, str] = dict(CENTROS_FALLBACK)
        self.centros: dict[str, str] = {
            k: self._aplicar_alias(v) for k, v in CENTROS_FALLBACK.items()
        }

    def _aplicar_alias(self, nombre_siiau: str) -> str:
        norm = _normalizar_nombre_centro(nombre_siiau)
        return self.alias_centros.get(norm, nombre_siiau.strip())

    async def cargar(self, client: httpx.AsyncClient) -> bool:
        try:
            response = await client.get(FORMA_CONSULTA_URL, timeout=15)
            response.raise_for_status()
            soup = BeautifulSoup(response.text, "html.parser")

            ciclos_raw: list[tuple[str, str]] = []
            select_ciclo = soup.find("select", {"name": "ciclop"})
            if select_ciclo:
                for opt in select_ciclo.find_all("option"):
                    val = (opt.get("value") or "").strip()
                    nombre = formatear_nombre_ciclo(val)
                    if nombre:
                        ciclos_raw.append((val, nombre))

            ciclos_raw.sort(key=lambda item: item[0], reverse=True)
            if ciclos_raw:
                self.ciclos = dict(ciclos_raw[:MAX_CICLOS_MOSTRAR])

            centros_orig: dict[str, str] = {}
            centros_disp: dict[str, str] = {}
            select_cu = soup.find("select", {"name": "cup"})
            if select_cu:
                for opt in select_cu.find_all("option"):
                    val = (opt.get("value") or "").strip()
                    if opt.contents:
                        text = str(opt.contents[0]).strip()
                    else:
                        text = opt.get_text(strip=True)

                    if not val or not text:
                        continue

                    parts = text.split(" - ", 1)
                    name = parts[1] if len(parts) == 2 else text
                    name = name.replace("\xa0", " ").strip()
                    centros_orig[val] = name
                    centros_disp[val] = self._aplicar_alias(name)

            if centros_disp:
                self.centros_raw = centros_orig
                self.centros = centros_disp

            logger.info(
                "Catalogo SIIAU cargado: %d ciclos recientes, %d centros.",
                len(self.ciclos),
                len(self.centros),
            )
            return True
        except Exception as e:
            logger.error("Error cargando catalogo de SIIAU: %s", e)
            return False

    def ciclo_mas_reciente(self) -> str:
        if not self.ciclos:
            return "202710"
        return next(iter(self.ciclos.keys()))

    def es_ciclo_desactualizado(self, ciclo_code: str) -> bool:
        if not ciclo_code:
            return False
        return ciclo_code != self.ciclo_mas_reciente()

    def nombre_ciclo(self, ciclo_code: str) -> str:
        if ciclo_code in self.ciclos:
            return self.ciclos[ciclo_code]
        return formatear_nombre_ciclo(ciclo_code) or ciclo_code

    def nombre_centro(self, cu_code: str) -> str:
        return self.centros.get(cu_code, cu_code)

    def buscar_centros(self, query: str) -> list[tuple[str, str]]:
        q = query.strip().lower()
        if not q:
            return list(self.centros.items())
        return [
            (code, disp)
            for code, disp in self.centros.items()
            if q in code.lower()
            or q in disp.lower()
            or q in self.centros_raw.get(code, "").lower()
        ]
