from datetime import datetime
import html
from typing import Any, Optional

from config import EFFECT_CONFETI
from filters import estado_seccion
from siiau.catalog import CatalogoSIIAU


def texto_bienvenida() -> str:
    return (
        "<b>Bienvenido al monitor de cupos SIIAU</b>\n\n"
        "<b>Como funciona en 3 pasos:</b>\n"
        "1. Elige tu Centro Universitario y ciclo escolar.\n"
        "2. Agrega las claves de tus materias.\n"
        "3. Recibe avisos cuando una seccion agotada (0) libere lugar, "
        "cuando se agote o cuando queden pocos lugares (10, 5, 3, 2, 1).\n\n"
        "<b>Glosario rapido:</b>\n"
        "• <b>NRC:</b> numero de seccion para registrar en SIIAU.\n"
        "• <b>CR:</b> creditos de la materia.\n"
        "• <b>CUP:</b> cupo total asignado a la seccion.\n"
        "• <b>DIS:</b> lugares disponibles en este momento.\n\n"
        "<b>Paso 1:</b> selecciona tu Centro Universitario abajo "
        "(o escribe su nombre/siglas en el chat para filtrarlo):"
    )


def texto_panel_principal(
    perfil: dict[str, Any],
    catalogo: CatalogoSIIAU,
    estado_global: dict[tuple[str, str, str], dict[str, dict[str, Any]]],
    nombres_materias: dict[tuple[str, str, str], str],
) -> str:
    cu = perfil.get("cu", "")
    ciclo = perfil.get("ciclo", "")
    nom_cu = html.escape(catalogo.nombre_centro(cu)) if cu else "Sin configurar"
    nom_ciclo = html.escape(catalogo.nombre_ciclo(ciclo)) if ciclo else "Sin configurar"

    estado_avisos = "Pausadas" if perfil.get("pausado") else "Activas"
    materias = perfil.get("materias", [])
    num_favs = sum(len(v) for v in perfil.get("nrcs_favoritos", {}).values())

    resumen = (
        f"<b>CONFIGURACION · {nom_cu}</b>\n\n"
        f"<b>Ciclo:</b> {nom_ciclo} | <b>Alertas:</b> {estado_avisos}\n"
        f"<b>Materias:</b> {len(materias)} | <b>⭐ Favoritos:</b> {num_favs}"
    )

    if materias:
        lineas_mat = []
        for clave in materias:
            key = (ciclo, cu, clave)
            nombre = html.escape(nombres_materias.get(key, clave)) # type: ignore
            cursos_map = estado_global.get(key, {})
            fav_cnt = len(perfil.get("nrcs_favoritos", {}).get(clave, []))
            prio_cnt = len(perfil.get("nrcs_prioridad", {}).get(clave, []))

            if cursos_map:
                con_cupo = sum(
                    1 for c in cursos_map.values() if c.get("disponibles_int", 0) > 0
                )
                disp_txt = f"{con_cupo} con cupo" if con_cupo > 0 else "Agotada"
            else:
                disp_txt = "Consultando..."

            extras = []
            if fav_cnt:
                extras.append(f"⭐ {fav_cnt}")
            if prio_cnt:
                extras.append(f"{prio_cnt} prio")
            extra_str = f" ({', '.join(extras)})" if extras else ""

            lineas_mat.append(
                f"• <code>{html.escape(clave)}</code> {nombre} — <b>{disp_txt}</b>{extra_str}"
            )
        resumen += "\n\n" + "\n".join(lineas_mat)
    else:
        resumen += (
            "\n\n<i>Aun no tienes materias en seguimiento. "
            "Usa el boton Agregar en la barra de abajo.</i>"
        )

    if ciclo and catalogo.es_ciclo_desactualizado(ciclo):
        reciente = catalogo.nombre_ciclo(catalogo.ciclo_mas_reciente())
        resumen += (
            f"\n\n<b>Aviso:</b> ya existe un ciclo mas reciente "
            f"(<b>{html.escape(reciente)}</b>). Puedes cambiarlo con el boton verde."
        )

    return resumen


def texto_ayuda() -> str:
    return (
        "<b>AYUDA Y ATAJOS</b>\n\n"
        "Usa la barra fija de abajo para navegar, o escribe cualquiera de estos comandos:\n\n"
        "/start — Abre Configuracion y reactiva la barra inferior.\n"
        "/agregar — Agrega una o varias claves (separadas por espacio o coma).\n"
        "/consultar — Consulta cualquier clave en SIIAU (aunque no la estes siguiendo).\n"
        "/favoritos — Tabla de tus ⭐ favoritos con boton de actualizar y cambio de cupos.\n"
        "/estado — Detalle completo de tus materias, secciones y profesores.\n"
        "/pausa y /reanudar — Pausa o reactiva alertas sin borrar tu lista.\n"
        "/eliminar — Quita una materia del seguimiento.\n\n"
        "<b>Cuando avisa el bot:</b>\n"
        "• Cuando una seccion en 0 (agotada) libera lugar.\n"
        "• Cuando se agota una seccion (llega a 0).\n"
        "• Cuando bajan los lugares a 10, 5, 3, 2 o 1.\n"
        "• Cuando se abre una nueva seccion, se cancela o cambia profesor/horario.\n\n"
        "<b>Modos por seccion (dentro de Gestionar NRCs):</b>\n"
        "• <b>Normal:</b> recibes avisos de esa seccion.\n"
        "• <b>⭐ Favorito:</b> destaca avisos con sonido, prioridad de envio, confeti y alerta sonora si se agota (no silencia otras secciones).\n"
        "• <b>Solo este NRC:</b> en esa materia solo te avisara de los NRCs marcados (las demas materias siguen normal).\n"
        "• <b>Silenciar NRC:</b> deja de avisarte solo de ese NRC especifico (el resto de la materia sigue activo).\n\n"
        "<i>Atajos heredados activos: /priorizar, /despriorizar, /ignorar y /designorar.</i>"
    )


def texto_gestion_nrcs(
    perfil: dict[str, Any],
    clave: str,
    nombre: str,
    cursos_ord: list[dict[str, Any]],
    pagina: int,
    total_pags: int,
    inicio: int,
    fin: int,
) -> str:
    prios = perfil.get("nrcs_prioridad", {}).get(clave, [])
    modo_mat = (
        f"Solo {len(prios)} NRC(s) priorizado(s)"
        if prios
        else "Todas las secciones (salvo silenciadas)"
    )

    encabezado = (
        f"<b>Gestionar NRCs — {html.escape(nombre)} ({html.escape(clave)})</b>\n"
        f"<b>Modo:</b> {modo_mat}"
    )
    if total_pags > 1:
        encabezado += f" | <i>Pagina {pagina + 1} de {total_pags}</i>"

    if not cursos_ord:
        return encabezado + "\n\nNo se encontraron secciones registradas en SIIAU."

    tarjetas = []
    for c in cursos_ord[inicio:fin]:
        nrc = c["nrc"]
        st = estado_seccion(perfil, clave, nrc)
        marcas = []
        if st["favorito"]:
            marcas.append("⭐")
        if st["priorizado"]:
            marcas.append("[Solo este]")
        elif st["ignorado"]:
            marcas.append("[Silenciado]")
        pref = f"{' '.join(marcas)} " if marcas else "• "

        tarjetas.append(
            f"{pref}<code>{html.escape(nrc)}</code> | <b>Sec {html.escape(c['seccion'])}</b> | "
            f"DIS <b>{html.escape(c['disponibles'])}/{html.escape(c['cup'])}</b>\n"
            f"  <b>Profesor:</b> {html.escape(c['profesor'])}\n"
            f"  <b>Horario:</b> {html.escape(c['horario'])}"
        )

    return (
        encabezado
        + "\n\n"
        + "\n\n".join(tarjetas)
        + "\n\n<i>Toca un NRC abajo para cambiar su estado:</i>"
    )


def texto_detalle_seccion(
    perfil: dict[str, Any], clave: str, curso: dict[str, Any]
) -> str:
    nrc = curso["nrc"]
    st = estado_seccion(perfil, clave, nrc)

    if st["priorizado"]:
        filtro_txt = "Solo este NRC (priorizado en esta materia)"
    elif st["ignorado"]:
        filtro_txt = "Silenciado"
    else:
        filtro_txt = "Normal"

    fav_txt = "⭐ Si" if st["favorito"] else "No"

    return (
        f"<b>{html.escape(curso['materia'])} ({html.escape(clave)})</b>\n\n"
        f"<b>NRC:</b> <code>{html.escape(nrc)}</code>\n"
        f"<b>Seccion:</b> {html.escape(curso['seccion'])} | <b>Creditos (CR):</b> {html.escape(curso['cr'])}\n"
        f"<b>Lugares disponibles:</b> {html.escape(curso['disponibles'])} / {html.escape(curso['cup'])}\n"
        f"<b>Profesor:</b> {html.escape(curso['profesor'])}\n"
        f"<b>Horario:</b> {html.escape(curso['horario'])}\n\n"
        f"<b>Favorito:</b> {fav_txt}\n"
        f"<b>Alertas:</b> {filtro_txt}"
    )


def texto_alerta(
    clave: str,
    nrc: str,
    curso: dict[str, Any],
    tipo: str,
    es_favorito: bool,
    detalle_extra: str = "",
) -> tuple[str, bool, Optional[str]]:
    """
    Construye el mensaje HTML de notificacion.
    Retorna (mensaje_html, disable_notification, message_effect_id).
    """
    estado_str = html.escape(str(curso["disponibles"]))
    disable_notification = False
    effect_id: Optional[str] = None
    nota_triste = ""

    if tipo == "NUEVA_SECCION":
        titulo = "NUEVA SECCION AGREGADA POR LA INSTITUCION"
        effect_id = EFFECT_CONFETI
    elif tipo == "LIBERADO":
        titulo = "CUPO LIBERADO"
        effect_id = EFFECT_CONFETI
    elif tipo == "CUPOS_HABILITADOS":
        titulo = "CUPOS HABILITADOS"
        effect_id = EFFECT_CONFETI
    elif tipo == "POCOS_LUGARES":
        titulo = f"QUEDAN POCOS LUGARES ({estado_str})"
    elif tipo == "AUMENTO_CUPO":
        titulo = "AMPLIACION DE CUPO"
    elif tipo == "AGOTADO":
        titulo = "CUPO AGOTADO"
        estado_str = "Sin lugares disponibles"
        if es_favorito:
            disable_notification = False
            nota_triste = (
                "\n\n<i>Que mala suerte... tu seccion favorita se quedo sin lugares. "
                "Seguire vigilandola por si alguien la suelta.</i>"
            )
        else:
            disable_notification = True
    elif tipo == "SECCION_CANCELADA":
        titulo = "SECCION CANCELADA / ELIMINADA DE SIIAU"
        estado_str = "Ya no aparece en oferta"
    elif tipo == "CAMBIO_PROFESOR":
        titulo = "CAMBIO DE PROFESOR"
    elif tipo == "CAMBIO_HORARIO":
        titulo = "CAMBIO DE HORARIO"
    else:
        titulo = "ACTUALIZACION DE OFERTA"

    if es_favorito:
        titulo = f"⭐ {titulo}"
        if tipo != "AGOTADO":
            disable_notification = False
            effect_id = EFFECT_CONFETI

    bloque_extra = f"\n{detalle_extra}" if detalle_extra else ""

    mensaje = (
        f"<b>{titulo}</b>\n\n"
        f"<b>Materia:</b> {html.escape(curso['materia'])} ({html.escape(clave)})\n"
        f"<b>NRC:</b> <code>{html.escape(nrc)}</code> | <b>Sec:</b> {html.escape(curso['seccion'])} | <b>CR:</b> {html.escape(curso['cr'])}\n"
        f"<b>Lugares:</b> {estado_str} | <b>CUP:</b> {html.escape(curso['cup'])}"
        f"{bloque_extra}\n\n"
        f"<b>Profesor:</b> {html.escape(curso['profesor'])}\n"
        f"<b>Horario:</b> {html.escape(curso['horario'])}"
        f"{nota_triste}"
    )
    return mensaje, disable_notification, effect_id


def _formatear_duracion(segundos: float) -> str:
    total = max(0, int(segundos))
    dias, rem = divmod(total, 86400)
    horas, rem = divmod(rem, 3600)
    minutos, segs = divmod(rem, 60)
    if dias > 0:
        return f"{dias}d {horas}h {minutos}m"
    if horas > 0:
        return f"{horas}h {minutos}m {segs}s"
    if minutos > 0:
        return f"{minutos}m {segs}s"
    return f"{segs}s"


def texto_admin(
    usuarios: dict[str, dict[str, Any]],
    stats: dict[str, Any],
    nombres_materias: dict[tuple[str, str, str], str],
    errores_recientes: list[str],
    catalogo: CatalogoSIIAU,
) -> str:
    activos = 0
    pausados = 0
    inactivos = 0
    conteo_materias: dict[tuple[str, str, str], int] = {}

    for perfil in usuarios.values():
        if not perfil.get("activo", True):
            inactivos += 1
            continue
        if perfil.get("pausado", False):
            pausados += 1
            continue
        activos += 1
        ciclo = perfil.get("ciclo", "")
        cu = perfil.get("cu", "")
        for cl in perfil.get("materias", []):
            key = (ciclo, cu, cl)
            conteo_materias[key] = conteo_materias.get(key, 0) + 1

    ahora = datetime.now()
    uptime = _formatear_duracion((ahora - stats["inicio_bot"]).total_seconds())
    ultimo_ok: Optional[datetime] = stats.get("ultimo_ciclo_ok")

    if stats.get("pausado_global"):
        estado_mon = "PAUSADO MANUALMENTE"
    elif stats.get("siiau_caido"):
        estado_mon = f"SIN RESPUESTA ({stats['fallos_consecutivos']} fallos)"
    elif not conteo_materias:
        estado_mon = "En espera (sin materias activas)"
    else:
        estado_mon = "Operativo"

    if ultimo_ok:
        hace = _formatear_duracion((ahora - ultimo_ok).total_seconds())
        ultimo_str = f"hace {hace} ({ultimo_ok:%H:%M:%S}) | {stats['duracion_ultimo_ciclo']:.2f}s"
    else:
        ultimo_str = "Aun sin ciclos completados"

    top_materias = sorted(conteo_materias.items(), key=lambda x: (-x[1], x[0]))[:8]
    if top_materias:
        lineas_top = []
        for key, cnt in top_materias:
            ciclo, cu, cl = key
            nom = html.escape(nombres_materias.get(key, cl))
            lineas_top.append(
                f"• <code>{html.escape(cl)}</code> ({html.escape(cu)}/{html.escape(catalogo.nombre_ciclo(ciclo))}) "
                f"- {nom}: <b>{cnt}</b>"
            )
        top_str = "\n".join(lineas_top)
    else:
        top_str = "Ninguna"

    if errores_recientes:
        err_str = "\n".join(f"• {html.escape(e)}" for e in errores_recientes[-5:])
    else:
        err_str = "Sin errores recientes"

    return (
        "<b>PANEL DE ADMINISTRACION</b>\n\n"
        f"<b>Uptime:</b> {uptime}\n"
        f"<b>Ciclo mas reciente SIIAU:</b> {html.escape(catalogo.nombre_ciclo(catalogo.ciclo_mas_reciente()))}\n"
        f"<b>Usuarios:</b> Activos {activos} | Pausados {pausados} | Inactivos {inactivos} | Total {len(usuarios)}\n\n"
        f"<b>Monitor SIIAU:</b> {estado_mon}\n"
        f"<b>Ultima consulta:</b> {ultimo_str}\n"
        f"<b>Ciclos exitosos:</b> {stats['ciclos_exitosos']}\n\n"
        f"<b>Materias mas seguidas ({len(conteo_materias)} unicas):</b>\n{top_str}\n\n"
        f"<b>Errores recientes:</b>\n{err_str}"
    )
