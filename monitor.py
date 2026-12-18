import asyncio
from datetime import datetime
import html
import logging
import time
from typing import Any, Optional

from config import (
    AUSENCIAS_PARA_CANCELACION,
    TIEMPO_ESPERA,
    UMBRALES_POCOS_LUGARES,
    UMBRAL_CAIDA_BRUSCA,
    UMBRAL_FALLOS_SIIAU,
)
from notificador import Notificador
from siiau.client import SiiauClient
from storage import Storage

logger = logging.getLogger("siiau_bot.monitor")


def detectar_cambios_materia(
    estado_previo: dict[str, dict[str, Any]],
    ausencias_previas: dict[str, int],
    cursos: list[dict[str, Any]],
    clave_es_nueva: bool,
) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]], dict[str, int]]:
    """
    Funcion pura de deteccion de cambios para una materia.
    Retorna (lista_eventos, nuevo_estado_nrcs, nuevas_ausencias).
    """
    if not cursos:
        return [], dict(estado_previo), dict(ausencias_previas)

    eventos: list[dict[str, Any]] = []
    nuevo_estado = {k: dict(v) for k, v in estado_previo.items()}
    nuevas_ausencias = dict(ausencias_previas)
    nrcs_vistos: set[str] = set()

    for curso_raw in cursos:
        curso = dict(curso_raw)
        nrc = curso["nrc"]
        nrcs_vistos.add(nrc)
        nuevas_ausencias.pop(nrc, None)

        try:
            disp_actual = int(curso["disponibles"])
            disp_valido = True
        except ValueError:
            disp_valido = False
            disp_actual = 0

        if nrc not in nuevo_estado:
            if not disp_valido:
                continue
            dato = dict(curso)
            dato["disponibles_int"] = disp_actual
            dato["ceros_consecutivos"] = 0
            nuevo_estado[nrc] = dato
            if not clave_es_nueva:
                eventos.append(
                    {
                        "nrc": nrc,
                        "curso": curso,
                        "tipo": "NUEVA_SECCION",
                        "detalle_extra": "",
                        "solo_favoritos": False,
                    }
                )
            continue

        prev = nuevo_estado[nrc]
        disp_pasado = prev["disponibles_int"]
        ceros_prev = int(prev.get("ceros_consecutivos", 0))
        ceros_actual = 0
        notifico_apertura = False

        try:
            cup_actual = int(curso["cup"])
            cup_pasado = int(prev["cup"])
            cup_valido = True
        except ValueError:
            cup_actual = 0
            cup_pasado = 0
            cup_valido = False

        if disp_valido:
            if disp_pasado <= 0 and disp_actual > 0:
                detalle = f"<b>Cambio:</b> Antes {disp_pasado} -&gt; Ahora {disp_actual}"
                if cup_valido and cup_actual > cup_pasado:
                    tipo_apertura = "CUPOS_HABILITADOS"
                    detalle += f" (CUP {cup_pasado} -&gt; {cup_actual})"
                else:
                    tipo_apertura = "LIBERADO"

                eventos.append(
                    {
                        "nrc": nrc,
                        "curso": curso,
                        "tipo": tipo_apertura,
                        "detalle_extra": detalle,
                        "solo_favoritos": False,
                    }
                )
                notifico_apertura = True

            elif disp_pasado > 0 and disp_actual <= 0:
                # Si cae de golpe desde muchos lugares (>= UMBRAL_CAIDA_BRUSCA), exige 2 lecturas seguidas
                if disp_pasado >= UMBRAL_CAIDA_BRUSCA and ceros_prev == 0:
                    ceros_actual = 1
                    logger.info(
                        "Caida brusca en %s NRC %s (%d -> %d). Confirmando en proximo ciclo.",
                        curso.get("clave"),
                        nrc,
                        disp_pasado,
                        disp_actual,
                    )
                    # Conservamos disp_pasado hasta confirmar en el siguiente ciclo
                    disp_actual = disp_pasado
                    curso["disponibles"] = prev["disponibles"]
                else:
                    ceros_actual = 0
                    eventos.append(
                        {
                            "nrc": nrc,
                            "curso": curso,
                            "tipo": "AGOTADO",
                            "detalle_extra": f"<b>Cambio:</b> Antes {disp_pasado} -&gt; Ahora 0",
                            "solo_favoritos": False,
                        }
                    )
            elif 0 < disp_actual < disp_pasado:
                if any(disp_actual <= u < disp_pasado for u in UMBRALES_POCOS_LUGARES):
                    eventos.append(
                        {
                            "nrc": nrc,
                            "curso": curso,
                            "tipo": "POCOS_LUGARES",
                            "detalle_extra": f"<b>Cambio:</b> Antes {disp_pasado} -&gt; Ahora {disp_actual}",
                            "solo_favoritos": False,
                        }
                    )
        else:
            disp_actual = disp_pasado
            ceros_actual = ceros_prev
            curso["disponibles"] = prev["disponibles"]

        if not notifico_apertura and cup_valido and cup_actual > cup_pasado:
            eventos.append(
                {
                    "nrc": nrc,
                    "curso": curso,
                    "tipo": "AUMENTO_CUPO",
                    "detalle_extra": f"<b>Cupo total:</b> Antes {cup_pasado} -&gt; Ahora {cup_actual}",
                    "solo_favoritos": True,
                }
            )

        if curso["profesor"] != prev["profesor"]:
            eventos.append(
                {
                    "nrc": nrc,
                    "curso": curso,
                    "tipo": "CAMBIO_PROFESOR",
                    "detalle_extra": (
                        f"<b>Antes:</b> {html.escape(prev['profesor'])}\n"
                        f"<b>Ahora:</b> {html.escape(curso['profesor'])}"
                    ),
                    "solo_favoritos": False,
                }
            )

        if curso["horario"] != prev["horario"]:
            eventos.append(
                {
                    "nrc": nrc,
                    "curso": curso,
                    "tipo": "CAMBIO_HORARIO",
                    "detalle_extra": (
                        f"<b>Antes:</b> {html.escape(prev['horario'])}\n"
                        f"<b>Ahora:</b> {html.escape(curso['horario'])}"
                    ),
                    "solo_favoritos": False,
                }
            )

        dato = dict(curso)
        dato["disponibles_int"] = disp_actual
        dato["ceros_consecutivos"] = ceros_actual
        nuevo_estado[nrc] = dato

    if not clave_es_nueva:
        for nrc_prev in list(nuevo_estado.keys()):
            if nrc_prev not in nrcs_vistos:
                contador = nuevas_ausencias.get(nrc_prev, 0) + 1
                nuevas_ausencias[nrc_prev] = contador
                if contador >= AUSENCIAS_PARA_CANCELACION:
                    curso_cancelado = nuevo_estado.pop(nrc_prev)
                    nuevas_ausencias.pop(nrc_prev, None)
                    eventos.append(
                        {
                            "nrc": nrc_prev,
                            "curso": curso_cancelado,
                            "tipo": "SECCION_CANCELADA",
                            "detalle_extra": "",
                            "solo_favoritos": False,
                        }
                    )

    return eventos, nuevo_estado, nuevas_ausencias


class MonitorOferta:
    def __init__(
        self,
        storage: Storage,
        siiau_client: SiiauClient,
        notificador: Notificador,
    ) -> None:
        self.storage = storage
        self.siiau_client = siiau_client
        self.notificador = notificador

        # Indexado por (ciclo, cu, clave)
        self.estado_global: dict[tuple[str, str, str], dict[str, dict[str, Any]]] = {}
        self.ausencias: dict[tuple[str, str, str], dict[str, int]] = {}
        self.nombres_materias: dict[tuple[str, str, str], str] = {}

        self.stats: dict[str, Any] = {
            "inicio_bot": datetime.now(),
            "ultimo_ciclo_ok": None,
            "duracion_ultimo_ciclo": 0.0,
            "ciclos_exitosos": 0,
            "fallos_consecutivos": 0,
            "siiau_caido": False,
            "pausado_global": False,
        }

    def poblar_estado_inicial(
        self, ciclo: str, cu: str, clave: str, cursos: list[dict[str, Any]]
    ) -> None:
        """Solo inicializa datos faltantes sin pisar contadores existentes del monitor."""
        if not cursos:
            return
        key = (ciclo, cu, clave)
        self.nombres_materias[key] = cursos[0]["materia"]
        bucket = self.estado_global.setdefault(key, {})
        for curso in cursos:
            nrc = curso["nrc"]
            try:
                disp_int = int(curso["disponibles"])
            except ValueError:
                continue
            if nrc not in bucket:
                dato = dict(curso)
                dato["disponibles_int"] = disp_int
                dato["ceros_consecutivos"] = 0
                bucket[nrc] = dato

    async def asegurar_datos_materia(
        self, ciclo: str, cu: str, clave: str
    ) -> dict[str, dict[str, Any]]:
        key = (ciclo, cu, clave)
        if not self.estado_global.get(key) and ciclo and cu:
            cursos = await self.siiau_client.buscar_materia(ciclo, cu, clave)
            if cursos:
                self.poblar_estado_inicial(ciclo, cu, clave, cursos)
        return self.estado_global.get(key, {})

    def buscar_clave_de_nrc(
        self, ciclo: str, cu: str, nrc: str, materias_usuario: list[str]
    ) -> Optional[str]:
        for clave in materias_usuario:
            if nrc in self.estado_global.get((ciclo, cu, clave), {}):
                return clave
        return None

    async def ejecutar(self) -> None:
        alerta_caida_enviada = False

        while True:
            try:
                if self.stats["pausado_global"]:
                    await asyncio.sleep(TIEMPO_ESPERA)
                    continue

                usuarios = self.storage.cargar()
                objetivos: set[tuple[str, str, str]] = set()
                for perfil in usuarios.values():
                    if not perfil.get("activo", True) or perfil.get("pausado", False):
                        continue
                    ciclo = perfil.get("ciclo", "")
                    cu = perfil.get("cu", "")
                    if not ciclo or not cu:
                        continue
                    for clave in perfil.get("materias", []):
                        objetivos.add((ciclo, cu, clave))

                for key_mem in list(self.estado_global.keys()):
                    if key_mem not in objetivos:
                        self.estado_global.pop(key_mem, None)
                        self.ausencias.pop(key_mem, None)

                if objetivos:
                    t0 = time.monotonic()
                    lista_obj = list(objetivos)
                    resultados = await asyncio.gather(
                        *(
                            self.siiau_client.buscar_materia(ci, cu, cl)
                            for ci, cu, cl in lista_obj
                        ),
                        return_exceptions=True,
                    )

                    hubo_respuesta = False
                    for key, res in zip(lista_obj, resultados):
                        if isinstance(res, BaseException) or res is None:
                            continue
                        hubo_respuesta = True
                        if not res:
                            continue

                        ciclo, cu, clave = key
                        self.nombres_materias[key] = res[0]["materia"]
                        self.storage.resolver_prioridades_legacy(
                            clave, {c["nrc"] for c in res}
                        )

                        clave_es_nueva = key not in self.estado_global
                        prev = self.estado_global.get(key, {})
                        aus_prev = self.ausencias.get(key, {})

                        eventos, nuevo_est, nuevas_aus = detectar_cambios_materia(
                            prev, aus_prev, res, clave_es_nueva
                        )
                        self.estado_global[key] = nuevo_est
                        self.ausencias[key] = nuevas_aus

                        for ev in eventos:
                            self.notificador.notificar_evento(
                                ciclo=ciclo,
                                cu=cu,
                                clave=clave,
                                nrc=ev["nrc"],
                                curso=ev["curso"],
                                tipo=ev["tipo"],
                                detalle_extra=ev["detalle_extra"],
                                solo_favoritos=ev["solo_favoritos"],
                            )

                    self.stats["duracion_ultimo_ciclo"] = time.monotonic() - t0

                    if hubo_respuesta:
                        if alerta_caida_enviada:
                            self.notificador.log_admin(
                                "SIIAU volvio a responder con normalidad."
                            )
                            alerta_caida_enviada = False
                        self.stats["fallos_consecutivos"] = 0
                        self.stats["siiau_caido"] = False
                        self.stats["ultimo_ciclo_ok"] = datetime.now()
                        self.stats["ciclos_exitosos"] += 1
                    else:
                        self.stats["fallos_consecutivos"] += 1
                        fallos = self.stats["fallos_consecutivos"]
                        self.notificador.registrar_error(
                            f"SIIAU sin respuesta ({fallos} ciclos seguidos)"
                        )
                        if fallos >= UMBRAL_FALLOS_SIIAU and not alerta_caida_enviada:
                            self.stats["siiau_caido"] = True
                            self.notificador.log_admin(
                                f"ALERTA: SIIAU lleva {fallos} ciclos seguidos sin responder."
                            )
                            alerta_caida_enviada = True

            except asyncio.CancelledError:
                logger.info("Monitor de oferta detenido.")
                raise
            except Exception as e:
                logger.exception("Error inesperado en monitor: %s", e)
                self.notificador.registrar_error(f"Monitor: {e}")

            await asyncio.sleep(TIEMPO_ESPERA)
