from typing import Any


def estado_seccion(perfil: dict[str, Any], clave: str, nrc: str) -> dict[str, bool]:
    favs = perfil.get("nrcs_favoritos", {}).get(clave, [])
    prios = perfil.get("nrcs_prioridad", {}).get(clave, [])
    igns = perfil.get("nrcs_ignorados", [])
    return {
        "favorito": nrc in favs,
        "priorizado": nrc in prios,
        "ignorado": nrc in igns,
    }


def debe_notificar_usuario(
    perfil: dict[str, Any],
    clave: str,
    nrc: str,
    tipo: str,
    solo_favoritos: bool = False,
) -> tuple[bool, bool]:
    """
    Evalua si un usuario debe recibir una alerta.
    Retorna (debe_notificar, es_favorito).
    """
    if not perfil.get("activo", True) or perfil.get("pausado", False):
        return False, False

    if clave not in perfil.get("materias", []):
        return False, False

    favs_materia = perfil.get("nrcs_favoritos", {}).get(clave, [])
    es_favorito = nrc in favs_materia

    if solo_favoritos and not es_favorito:
        return False, False

    # La apertura de una nueva seccion siempre se notifica
    if tipo == "NUEVA_SECCION":
        return True, es_favorito

    # Prioridad estricta (solo aplica a esta materia)
    prios_materia = perfil.get("nrcs_prioridad", {}).get(clave, [])
    ignorados = perfil.get("nrcs_ignorados", [])

    if len(prios_materia) > 0:
        if nrc not in prios_materia:
            return False, es_favorito
    else:
        if nrc in ignorados:
            return False, es_favorito

    return True, es_favorito
