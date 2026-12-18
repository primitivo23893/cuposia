import json
import logging
import os
from typing import Any, Optional

from config import ARCHIVO_USUARIOS

logger = logging.getLogger("siiau_bot.storage")


class Storage:
    def __init__(self, ruta: str = ARCHIVO_USUARIOS) -> None:
        self.ruta = ruta
        self._cache: Optional[dict[str, dict[str, Any]]] = None

    @staticmethod
    def _normalizar_perfil(perfil: dict[str, Any]) -> bool:
        modificado = False

        if "materias" not in perfil or not isinstance(perfil["materias"], list):
            perfil["materias"] = []
            modificado = True

        if "nrcs_ignorados" not in perfil or not isinstance(perfil["nrcs_ignorados"], list):
            perfil["nrcs_ignorados"] = []
            modificado = True

        if "nrcs_prioridad" not in perfil:
            perfil["nrcs_prioridad"] = {}
            modificado = True
        elif isinstance(perfil["nrcs_prioridad"], list):
            lista_vieja = list(dict.fromkeys(perfil["nrcs_prioridad"]))
            nuevo_mapa: dict[str, list[str]] = {}
            if lista_vieja:
                if len(perfil["materias"]) == 1:
                    nuevo_mapa[perfil["materias"][0]] = lista_vieja
                else:
                    nuevo_mapa["__legacy__"] = lista_vieja
            perfil["nrcs_prioridad"] = nuevo_mapa
            modificado = True

        if "nrcs_favoritos" not in perfil or not isinstance(perfil["nrcs_favoritos"], dict):
            perfil["nrcs_favoritos"] = {}
            modificado = True

        if "cu" not in perfil:
            perfil["cu"] = ""
            modificado = True
        if "ciclo" not in perfil:
            perfil["ciclo"] = ""
            modificado = True
        if "onboarded" not in perfil:
            perfil["onboarded"] = bool(perfil["cu"] and perfil["ciclo"])
            modificado = True
        if "pausado" not in perfil:
            perfil["pausado"] = False
            modificado = True
        if "activo" not in perfil:
            perfil["activo"] = True
            modificado = True

        return modificado

    def cargar(self) -> dict[str, dict[str, Any]]:
        if self._cache is not None:
            return self._cache

        if not os.path.exists(self.ruta):
            self._cache = {}
            return self._cache

        try:
            with open(self.ruta, "r", encoding="utf-8") as f:
                data = json.load(f)
        except Exception as e:
            logger.error("Error leyendo %s: %s", self.ruta, e)
            data = {}

        hubo_migracion = False
        for perfil in data.values():
            if self._normalizar_perfil(perfil):
                hubo_migracion = True

        self._cache = data
        if hubo_migracion:
            self.guardar(data)
        return data

    def guardar(self, usuarios: dict[str, dict[str, Any]]) -> None:
        self._cache = usuarios
        tmp_path = f"{self.ruta}.tmp"
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(usuarios, f, indent=4, ensure_ascii=False)
        os.replace(tmp_path, self.ruta)

    def obtener_perfil(self, user_id: int | str, reactivar: bool = False) -> dict[str, Any]:
        usuarios = self.cargar()
        uid = str(user_id)
        modificado = False

        if uid not in usuarios:
            usuarios[uid] = {
                "activo": True,
                "pausado": False,
                "onboarded": False,
                "cu": "",
                "ciclo": "",
                "materias": [],
                "nrcs_favoritos": {},
                "nrcs_prioridad": {},
                "nrcs_ignorados": [],
            }
            modificado = True
        else:
            if self._normalizar_perfil(usuarios[uid]):
                modificado = True
            if reactivar and not usuarios[uid].get("activo", True):
                usuarios[uid]["activo"] = True
                modificado = True

        if modificado:
            self.guardar(usuarios)
        return usuarios[uid]

    def actualizar_perfil(self, user_id: int | str, perfil: dict[str, Any]) -> None:
        usuarios = self.cargar()
        usuarios[str(user_id)] = perfil
        self.guardar(usuarios)

    def desactivar_usuario(self, user_id: int | str) -> None:
        usuarios = self.cargar()
        uid = str(user_id)
        if uid in usuarios and usuarios[uid].get("activo", True):
            usuarios[uid]["activo"] = False
            self.guardar(usuarios)
            logger.warning("Usuario %s marcado como inactivo (bloqueo el bot).", uid)

    @staticmethod
    def obtener_prioridades(perfil: dict[str, Any], clave: str) -> list[str]:
        prio_map = perfil.get("nrcs_prioridad", {})
        if not isinstance(prio_map, dict):
            return []
        return list(prio_map.get(clave, []))

    @staticmethod
    def obtener_favoritos(perfil: dict[str, Any], clave: str) -> list[str]:
        fav_map = perfil.get("nrcs_favoritos", {})
        if not isinstance(fav_map, dict):
            return []
        return list(fav_map.get(clave, []))

    def resolver_prioridades_legacy(self, clave: str, nrcs_clave: set[str]) -> None:
        usuarios = self.cargar()
        modificado = False
        for perfil in usuarios.values():
            prio_map = perfil.get("nrcs_prioridad", {})
            if not isinstance(prio_map, dict) or "__legacy__" not in prio_map:
                continue
            legacy = prio_map["__legacy__"]
            coincidentes = [n for n in legacy if n in nrcs_clave]
            if coincidentes and clave in perfil["materias"]:
                actual = prio_map.setdefault(clave, [])
                for n in coincidentes:
                    if n not in actual:
                        actual.append(n)
                restantes = [n for n in legacy if n not in coincidentes]
                if restantes:
                    prio_map["__legacy__"] = restantes
                else:
                    prio_map.pop("__legacy__", None)
                modificado = True
        if modificado:
            self.guardar(usuarios)

    @staticmethod
    def limpiar_materia(
        perfil: dict[str, Any], clave: str, nrcs_de_clave: Optional[set[str]] = None
    ) -> None:
        if clave in perfil["materias"]:
            perfil["materias"].remove(clave)

        if isinstance(perfil.get("nrcs_prioridad"), dict):
            perfil["nrcs_prioridad"].pop(clave, None)

        if isinstance(perfil.get("nrcs_favoritos"), dict):
            perfil["nrcs_favoritos"].pop(clave, None)

        if nrcs_de_clave:
            perfil["nrcs_ignorados"] = [
                n for n in perfil["nrcs_ignorados"] if n not in nrcs_de_clave
            ]
