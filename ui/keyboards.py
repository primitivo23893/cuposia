from typing import Any, Optional
from urllib.parse import quote

from config import CENTROS_POR_PAGINA
from filters import estado_seccion
from siiau.catalog import CatalogoSIIAU

# Textos fijos de la barra inferior (ReplyKeyboardMarkup persistente)
BTN_MIS_MATERIAS = "Mis materias"
BTN_CONSULTAR = "Consultar oferta"
BTN_AGREGAR = "Agregar"
BTN_FAVORITOS = "⭐ Favoritos"
BTN_CONFIG = "Configuración"


def btn(
    text: str,
    callback_data: Optional[str] = None,
    url: Optional[str] = None,
    copy_text: Optional[str] = None,
    style: Optional[str] = None,  # "primary" (azul), "success" (verde), "danger" (rojo)
) -> dict[str, Any]:
    data: dict[str, Any] = {"text": text}
    if callback_data is not None:
        data["callback_data"] = callback_data
    elif url is not None:
        data["url"] = url
    elif copy_text is not None:
        data["copy_text"] = {"text": copy_text}
    if style:
        data["style"] = style
    return data


def inline_kb(rows: list[list[dict[str, Any]]]) -> dict[str, Any]:
    return {"inline_keyboard": rows}


def kb_barra_inferior() -> dict[str, Any]:
    return {
        "keyboard": [
            [{"text": BTN_MIS_MATERIAS}, {"text": BTN_CONSULTAR}],
            [{"text": BTN_AGREGAR}, {"text": BTN_FAVORITOS}, {"text": BTN_CONFIG}],
        ],
        "resize_keyboard": True,
        "is_persistent": True,
    }


def kb_panel_principal(
    perfil: dict[str, Any], catalogo: CatalogoSIIAU
) -> dict[str, Any]:
    pausado = perfil.get("pausado", False)
    btn_pausa = (
        btn("Reanudar avisos", callback_data="menu:pausa", style="success")
        if pausado
        else btn("Pausar avisos", callback_data="menu:pausa", style="danger")
    )

    filas: list[list[dict[str, Any]]] = []

    ciclo = perfil.get("ciclo", "")
    if ciclo and catalogo.es_ciclo_desactualizado(ciclo):
        nom_rec = catalogo.nombre_ciclo(catalogo.ciclo_mas_reciente())
        filas.append(
            [btn(f"Actualizar a ciclo {nom_rec}", callback_data="cfg:latest", style="success")]
        )

    filas.extend(
        [
            [
                btn_pausa,
                btn("Cambiar Centro / Ciclo", callback_data="menu:cfg", style="primary"),
            ],
            [
                btn("Compartir mis materias", callback_data="menu:share", style="success"),
                btn("Eliminar materias", callback_data="mat:delmenu", style="danger"),
            ],
            [btn("Ayuda", callback_data="menu:help")],
        ]
    )
    return inline_kb(filas)


def kb_centros(
    centros: list[tuple[str, str]],
    prefijo: str,
    pagina: int = 0,
    mostrar_volver: bool = False,
) -> dict[str, Any]:
    total = len(centros)
    total_pags = max(1, (total + CENTROS_POR_PAGINA - 1) // CENTROS_POR_PAGINA)
    pagina = max(0, min(pagina, total_pags - 1))
    inicio = pagina * CENTROS_POR_PAGINA
    bloque = centros[inicio : inicio + CENTROS_POR_PAGINA]

    filas: list[list[dict[str, Any]]] = []
    for code, name in bloque:
        etiqueta = f"{code} - {name}"[:58]
        filas.append([btn(etiqueta, callback_data=f"{prefijo}:scu:{code}")])

    if total_pags > 1:
        nav = []
        if pagina > 0:
            nav.append(
                btn("Anterior", callback_data=f"{prefijo}:cu:{pagina - 1}", style="primary")
            )
        if pagina < total_pags - 1:
            nav.append(
                btn("Siguiente", callback_data=f"{prefijo}:cu:{pagina + 1}", style="primary")
            )
        if nav:
            filas.append(nav)

    if mostrar_volver:
        filas.append([btn("Volver a Configuración", callback_data="menu:panel", style="primary")])
    return inline_kb(filas)


def kb_ciclos(
    catalogo: CatalogoSIIAU, prefijo: str, mostrar_volver: bool = False
) -> dict[str, Any]:
    reciente = catalogo.ciclo_mas_reciente()
    filas: list[list[dict[str, Any]]] = []
    for code, nombre in catalogo.ciclos.items():
        es_rec = code == reciente
        etiqueta = f"{nombre} (Mas reciente)" if es_rec else nombre
        filas.append(
            [
                btn(
                    etiqueta,
                    callback_data=f"{prefijo}:scic:{code}",
                    style="success" if es_rec else None,
                )
            ]
        )
    if mostrar_volver:
        filas.append([btn("Volver a Configuración", callback_data="menu:panel", style="primary")])
    return inline_kb(filas)


def kb_lista_materias(
    perfil: dict[str, Any],
    nombres_cache: dict[tuple[str, str, str], str],
    prefijo: str = "mat:tbl",
    mostrar_acciones_eliminar: bool = False,
) -> dict[str, Any]:
    ciclo = perfil.get("ciclo", "")
    cu = perfil.get("cu", "")
    filas: list[list[dict[str, Any]]] = []

    for clave in perfil.get("materias", []):
        nombre = nombres_cache.get((ciclo, cu, clave), clave)
        fav_cnt = len(perfil.get("nrcs_favoritos", {}).get(clave, []))
        marca = f" ⭐{fav_cnt}" if fav_cnt else ""
        filas.append(
            [btn(f"{nombre[:32]} ({clave}){marca}", callback_data=f"{prefijo}:{clave}")] # type: ignore
        )

    if mostrar_acciones_eliminar and perfil.get("materias"):
        filas.append(
            [
                btn("Eliminar una", callback_data="mat:delmenu", style="danger"),
                btn("Eliminar todas", callback_data="mat:delall", style="danger"),
            ]
        )
    elif prefijo == "mat:del" and len(perfil.get("materias", [])) > 1:
        filas.append([btn("Eliminar todas", callback_data="mat:delall", style="danger")])

    return inline_kb(filas)


def kb_tabla_materia(clave: str, esta_seguida: bool = True) -> dict[str, Any]:
    if not esta_seguida:
        return inline_kb(
            [
                [
                    btn("Agregar a mis materias", callback_data=f"mat:add:{clave}", style="success"),
                    btn("Actualizar tabla", callback_data=f"mat:ref:{clave}", style="primary"),
                ]
            ]
        )

    return inline_kb(
        [
            [
                btn("Actualizar tabla", callback_data=f"mat:ref:{clave}", style="primary"),
                btn("⭐ Favoritos / Priorizar", callback_data=f"mat:nrcs_new:{clave}:0", style="success"),
            ],
            [
                btn("Compartir materia", callback_data=f"mat:shr:{clave}"),
                btn("Eliminar", callback_data=f"mat:del:{clave}", style="danger"),
            ],
        ]
    )


def kb_gestion_nrcs(
    perfil: dict[str, Any],
    clave: str,
    cursos_ordenados: list[dict[str, Any]],
    pagina: int,
    total_paginas: int,
    inicio: int,
    fin: int,
) -> dict[str, Any]:
    filas: list[list[dict[str, Any]]] = []
    fila_actual: list[dict[str, Any]] = []

    for c in cursos_ordenados[inicio:fin]:
        nrc = c["nrc"]
        st = estado_seccion(perfil, clave, nrc)
        marcas = []
        if st["favorito"]:
            marcas.append("⭐")
        if st["priorizado"]:
            marcas.append("[P]")
        elif st["ignorado"]:
            marcas.append("[Sil]")
        pref = f"{' '.join(marcas)} " if marcas else ""
        etiqueta = f"{pref}{nrc} ({c['seccion']} · {c['disponibles']}/{c['cup']})"

        fila_actual.append(
            btn(etiqueta[:30], callback_data=f"mat:nrc:{clave}:{nrc}:{pagina}")
        )
        if len(fila_actual) == 2:
            filas.append(fila_actual)
            fila_actual = []
    if fila_actual:
        filas.append(fila_actual)

    if total_paginas > 1:
        nav = []
        if pagina > 0:
            nav.append(
                btn("Anterior", callback_data=f"mat:nrcs:{clave}:{pagina - 1}", style="primary")
            )
        if pagina < total_paginas - 1:
            nav.append(
                btn("Siguiente", callback_data=f"mat:nrcs:{clave}:{pagina + 1}", style="primary")
            )
        if nav:
            filas.append(nav)

    filas.append(
        [btn("Ver tabla de oferta", callback_data=f"mat:tbl:{clave}", style="primary")]
    )
    return inline_kb(filas)


def kb_seccion_acciones(
    perfil: dict[str, Any], clave: str, nrc: str, pagina: int
) -> dict[str, Any]:
    st = estado_seccion(perfil, clave, nrc)
    fav_txt = "⭐ Quitar favorito" if st["favorito"] else "⭐ Marcar favorito"

    btn_norm = "[Activo] Normal" if (not st["priorizado"] and not st["ignorado"]) else "Normal"
    btn_prio = "[Activo] Solo este NRC" if st["priorizado"] else "Solo este NRC"
    btn_ign = "[Activo] Silenciado" if st["ignorado"] else "Silenciar NRC"

    return inline_kb(
        [
            [btn(f"Copiar NRC {nrc}", copy_text=nrc, style="success")],
            [btn(fav_txt, callback_data=f"mat:set:{clave}:{nrc}:f:{pagina}")],
            [
                btn(btn_norm, callback_data=f"mat:set:{clave}:{nrc}:n:{pagina}"),
                btn(btn_prio, callback_data=f"mat:set:{clave}:{nrc}:p:{pagina}"),
            ],
            [
                btn(
                    btn_ign,
                    callback_data=f"mat:set:{clave}:{nrc}:i:{pagina}",
                    style="danger" if not st["ignorado"] else "success",
                ),
                btn("Volver a NRCs", callback_data=f"mat:nrcs:{clave}:{pagina}", style="primary"),
            ],
        ]
    )


def kb_confirmar_eliminar(clave: str) -> dict[str, Any]:
    return inline_kb(
        [
            [
                btn(f"Si, eliminar {clave}", callback_data=f"mat:delc:{clave}", style="danger"),
                btn("Cancelar", callback_data=f"mat:tbl:{clave}", style="primary"),
            ]
        ]
    )


def kb_confirmar_eliminar_todas(cantidad: int) -> dict[str, Any]:
    return inline_kb(
        [
            [
                btn(f"Si, eliminar las {cantidad}", callback_data="mat:delallc", style="danger"),
                btn("Cancelar", callback_data="mat:delcancel", style="primary"),
            ]
        ]
    )


def kb_tabla_favoritos(filas_fav: list[dict[str, Any]]) -> dict[str, Any]:
    rows: list[list[dict[str, Any]]] = [
        [
            btn("Actualizar", callback_data="fav:ref", style="primary"),
            btn("Quitar favorito", callback_data="fav:manage", style="danger"),
        ]
    ]

    fila_copiar: list[dict[str, Any]] = []
    for item in filas_fav[:10]:
        nrc = item["nrc"]
        fila_copiar.append(btn(f"Copiar {nrc}", copy_text=nrc, style="success"))
        if len(fila_copiar) == 2:
            rows.append(fila_copiar)
            fila_copiar = []
    if fila_copiar:
        rows.append(fila_copiar)

    return inline_kb(rows)


def kb_quitar_favoritos(
    pares: list[tuple[str, str, Optional[dict[str, Any]]]]
) -> dict[str, Any]:
    rows: list[list[dict[str, Any]]] = []
    for clave, nrc, curso in pares:
        if curso:
            etiqueta = f"Quitar ⭐ {nrc} ({clave} {curso['seccion']} · {curso['disponibles']}/{curso['cup']})"
        else:
            etiqueta = f"Quitar ⭐ {nrc} ({clave})"
        rows.append([btn(etiqueta[:58], callback_data=f"fav:rm:{clave}:{nrc}")])

    if pares:
        rows.append([btn("Vaciar todos los favoritos", callback_data="fav:clear", style="danger")])
    rows.append([btn("Volver a tabla ⭐", callback_data="fav:back", style="primary")])
    return inline_kb(rows)


def kb_alerta(
    clave: str,
    nrc: str,
    tipo: str,
    es_favorito: bool,
    es_priorizado: bool = False,
    es_silenciado: bool = False,
) -> dict[str, Any]:
    filas: list[list[dict[str, Any]]] = []

    if tipo != "SECCION_CANCELADA":
        filas.append([btn(f"Copiar NRC {nrc}", copy_text=nrc, style="success")])

        fav_txt = "⭐ Quitar favorito" if es_favorito else "⭐ Favorito"
        prio_txt = "Todos en materia" if es_priorizado else "Solo este NRC"
        sil_txt = "Activar NRC" if es_silenciado else "Silenciar NRC"
        sil_style = "success" if es_silenciado else "danger"

        filas.append(
            [
                btn(fav_txt, callback_data=f"al:f:{clave}:{nrc}"),
                btn(prio_txt, callback_data=f"al:p:{clave}:{nrc}"),
            ]
        )
        filas.append(
            [
                btn(sil_txt, callback_data=f"al:i:{clave}:{nrc}", style=sil_style),
                btn(
                    f"Ya me inscribi ({clave})",
                    callback_data=f"al:ok:{clave}",
                    style="primary",
                ),
            ]
        )
    else:
        filas.append(
            [
                btn(
                    f"Ya me inscribi (dejar de seguir {clave})",
                    callback_data=f"al:ok:{clave}",
                    style="primary",
                )
            ]
        )

    return inline_kb(filas)


def kb_compartir(url_bot: str, texto_share: str) -> dict[str, Any]:
    share_link = (
        f"https://t.me/share/url?url={quote(url_bot, safe='')}"
        f"&text={quote(texto_share, safe='')}"
    )
    return inline_kb(
        [
            [btn("Compartir en otro chat", url=share_link, style="success")],
            [btn("Copiar enlace", copy_text=url_bot, style="primary")],
        ]
    )


def kb_confirmar_deeplink(
    es_desactualizado: bool,
    nombre_reciente: str,
    nombre_link: str,
    num_claves: int,
) -> dict[str, Any]:
    sufijo = f" y agregar {num_claves}" if num_claves > 0 else ""
    if es_desactualizado:
        return inline_kb(
            [
                [
                    btn(
                        f"Usar {nombre_reciente} (mas reciente){sufijo}",
                        callback_data="dl:latest",
                        style="success",
                    )
                ],
                [
                    btn(
                        f"Usar {nombre_link} (del enlace){sufijo}",
                        callback_data="dl:orig",
                    )
                ],
                [btn("Cancelar", callback_data="dl:cancel", style="danger")],
            ]
        )

    txt_ok = (
        f"Agregar estas {num_claves} materia(s)"
        if num_claves > 0
        else "Usar este Centro y Ciclo"
    )
    return inline_kb(
        [
            [btn(txt_ok, callback_data="dl:orig", style="success")],
            [btn("Cancelar", callback_data="dl:cancel", style="danger")],
        ]
    )


def kb_admin(monitor_pausado: bool) -> dict[str, Any]:
    btn_mon = (
        btn("Reanudar monitoreo global", callback_data="adm:tog", style="success")
        if monitor_pausado
        else btn("Pausar monitoreo global", callback_data="adm:tog", style="danger")
    )
    return inline_kb(
        [
            [btn_mon],
            [
                btn("Actualizar panel", callback_data="adm:ref", style="primary"),
                btn("Refrescar catalogo SIIAU", callback_data="adm:cat", style="primary"),
            ],
        ]
    )


def kb_broadcast_confirmar() -> dict[str, Any]:
    return inline_kb(
        [
            [
                btn("Enviar a todos", callback_data="adm:bc_ok", style="success"),
                btn("Cancelar", callback_data="adm:bc_no", style="danger"),
            ]
        ]
    )
