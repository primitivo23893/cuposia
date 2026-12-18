import asyncio
import logging
from typing import Any, Optional

import httpx
from bs4 import BeautifulSoup

from config import CONSULTA_OFERTA_URL, MAX_CONCURRENCIA_SIIAU
from siiau.parser import parse_course_data

logger = logging.getLogger("siiau_bot.siiau.client")


class SiiauClient:
    def __init__(self) -> None:
        self.client: Optional[httpx.AsyncClient] = None
        self._sem = asyncio.Semaphore(MAX_CONCURRENCIA_SIIAU)

    async def iniciar(self) -> None:
        self.client = httpx.AsyncClient(
            timeout=httpx.Timeout(12.0),
            limits=httpx.Limits(max_connections=25, max_keepalive_connections=12),
        )

    async def cerrar(self) -> None:
        if self.client is not None:
            await self.client.aclose()
            self.client = None

    async def buscar_materia(
        self, ciclo: str, cu: str, clave: str
    ) -> Optional[list[dict[str, Any]]]:
        if self.client is None:
            logger.error("SiiauClient no inicializado al consultar %s", clave)
            return None

        payload = {
            "ciclop": ciclo,
            "cup": cu,
            "crsep": clave,
            "mostrarp": "200",
        }
        async with self._sem:
            try:
                response = await self.client.post(
                    CONSULTA_OFERTA_URL, data=payload, timeout=12
                )
                response.raise_for_status()
                soup = BeautifulSoup(response.text, "html.parser")
                return parse_course_data(soup)
            except Exception as e:
                logger.warning(
                    "Error consultando SIIAU (%s/%s/%s): %s", ciclo, cu, clave, e
                )
                return None
