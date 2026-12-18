import re
from typing import Optional

MAX_START_PAYLOAD = 64


def parsear_claves(texto: str) -> list[str]:
    brutas = re.split(r"[\s,;]+", texto.strip().upper())
    unicas: list[str] = []
    for c in brutas:
        limpia = re.sub(r"[^A-Z0-9]", "", c)
        if limpia and limpia not in unicas:
            unicas.append(limpia)
    return unicas


def construir_deeplink(
    bot_username: str,
    cu: str,
    ciclo: str,
    claves: Optional[list[str]] = None,
) -> tuple[str, list[str], list[str]]:
    """
    Construye un deep link de Telegram respetando el limite de 64 caracteres.
    Retorna (url, claves_incluidas, claves_omitidas).
    """
    cu_clean = re.sub(r"[^A-Za-z0-9]", "", cu.strip().upper()) or "D"
    ciclo_clean = re.sub(r"[^0-9]", "", ciclo.strip()) or "202710"

    if not claves:
        payload = f"c_{cu_clean}_{ciclo_clean}"
        return f"https://t.me/{bot_username}?start={payload}", [], []

    prefijo = f"p_{cu_clean}_{ciclo_clean}_"
    incluidas: list[str] = []
    omitidas: list[str] = []

    for cl in claves:
        cl_clean = re.sub(r"[^A-Z0-9]", "", cl.strip().upper())
        if not cl_clean or cl_clean in incluidas:
            continue
        candidato = prefijo + "-".join(incluidas + [cl_clean])
        if len(candidato) <= MAX_START_PAYLOAD:
            incluidas.append(cl_clean)
        else:
            omitidas.append(cl_clean)

    if incluidas:
        payload = prefijo + "-".join(incluidas)
    else:
        payload = f"c_{cu_clean}_{ciclo_clean}"

    return f"https://t.me/{bot_username}?start={payload}", incluidas, omitidas


def parsear_payload_start(args: Optional[str]) -> dict[str, object]:
    """
    Decodifica el parametro `start` de Telegram.
    Formatos soportados:
    - p_<CU>_<CICLO>_<CLAVE1>-<CLAVE2>-...
    - m_<CU>_<CICLO>_<CLAVE> (compatibilidad)
    - c_<CU>_<CICLO>
    - <CLAVE> o <CLAVE1>-<CLAVE2>
    """
    if not args:
        return {}
    raw = args.strip()
    if not raw:
        return {}

    if raw.startswith("p_") or raw.startswith("m_"):
        partes = raw.split("_", 3)
        if len(partes) == 4:
            claves = [
                re.sub(r"[^A-Z0-9]", "", c.upper())
                for c in partes[3].split("-")
                if re.sub(r"[^A-Z0-9]", "", c.upper())
            ]
            return {
                "cu": partes[1].upper(),
                "ciclo": partes[2],
                "claves": list(dict.fromkeys(claves)),
            }
    elif raw.startswith("c_"):
        partes = raw.split("_", 2)
        if len(partes) == 3:
            return {"cu": partes[1].upper(), "ciclo": partes[2], "claves": []}
    else:
        claves = [
            re.sub(r"[^A-Z0-9]", "", c.upper())
            for c in raw.split("-")
            if re.sub(r"[^A-Z0-9]", "", c.upper())
        ]
        if claves:
            return {"claves": list(dict.fromkeys(claves))}

    return {}
