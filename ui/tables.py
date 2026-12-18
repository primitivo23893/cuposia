import html
from typing import Any, Optional


def limpiar_celda_md(texto: str) -> str:
    return (
        texto.replace("\n", " ")
        .replace("|", "-")
        .replace("*", "")
        .replace("_", " ")
        .replace("`", "'")
        .strip()
    )


def generar_tabla_oferta_md(
    nombre_materia: str,
    clave: str,
    cursos: list[dict[str, Any]],
    hora_actualizacion: Optional[str] = None,
    nota: str = "",
) -> str:
    encabezado = f"**{limpiar_celda_md(nombre_materia)} ({clave})**"
    tabla = "| NRC | Sec | CR | CUP | DIS | Horario | Profesor |\n"
    tabla += "|:---|:---|:---|:---|:---|:---|:---|\n"
    for c in cursos:
        horario = limpiar_celda_md(c["horario"])
        profesor = limpiar_celda_md(c["profesor"])
        tabla += (
            f"| {c['nrc']} | {c['seccion']} | {c['cr']} | {c['cup']} | "
            f"{c['disponibles']} | {horario} | {profesor} |\n"
        )
    partes = [encabezado, tabla.rstrip()]
    if hora_actualizacion:
        partes.append(f"_Actualizado: {hora_actualizacion}_")
    if nota:
        partes.append(f"_{nota}_")
    return "\n\n".join(partes)


def generar_bloques_oferta_html(
    nombre_materia: str,
    clave: str,
    cursos: list[dict[str, Any]],
    hora_actualizacion: Optional[str] = None,
    nota_html: str = "",
) -> list[str]:
    cabecera = f"<b>{html.escape(nombre_materia)} ({html.escape(clave)})</b>"
    if hora_actualizacion:
        cabecera += f"\n<i>Actualizado: {html.escape(hora_actualizacion)}</i>"
    bloques = [cabecera]
    for c in cursos:
        bloques.append(
            f"<b>NRC:</b> <code>{html.escape(c['nrc'])}</code> | "
            f"<b>Sec:</b> {html.escape(c['seccion'])} | "
            f"<b>CR:</b> {html.escape(c['cr'])}\n"
            f"<b>Lugares:</b> {html.escape(c['disponibles'])} / {html.escape(c['cup'])}\n"
            f"<b>Profesor:</b> {html.escape(c['profesor'])}\n"
            f"<b>Horario:</b> {html.escape(c['horario'])}"
        )
    if nota_html:
        bloques.append(nota_html)
    return bloques


def generar_tabla_favoritos_md(
    filas: list[dict[str, Any]],
    hora_actual: str,
    hora_anterior: Optional[str] = None,
) -> str:
    tabla = "| NRC | Materia | Sec | CUP | DIS | Cambio | Profesor |\n"
    tabla += "|:---|:---|:---|:---|:---|:---|:---|\n"
    for f in filas:
        materia = limpiar_celda_md(f"{f['materia']} ({f['clave']})")
        profesor = limpiar_celda_md(f["profesor"])
        tabla += (
            f"| {f['nrc']} | {materia} | {f['seccion']} | {f['cup']} | "
            f"**{f['disponibles']}** | {f['cambio']} | {profesor} |\n"
        )

    pie = f"_Actualizado: {hora_actual}"
    if hora_anterior:
        pie += f" (comparado contra {hora_anterior})"
    pie += "_"

    return f"**⭐ Favoritos en seguimiento**\n\n{tabla.rstrip()}\n\n{pie}"


def generar_bloques_favoritos_html(
    filas: list[dict[str, Any]],
    hora_actual: str,
    hora_anterior: Optional[str] = None,
) -> list[str]:
    pie = f"<i>Actualizado: {html.escape(hora_actual)}"
    if hora_anterior:
        pie += f" (comparado contra {html.escape(hora_anterior)})"
    pie += "</i>"

    bloques = [f"<b>⭐ Favoritos en seguimiento</b>\n{pie}"]
    for f in filas:
        bloques.append(
            f"⭐ <code>{html.escape(f['nrc'])}</code> | "
            f"<b>{html.escape(f['materia'])} ({html.escape(f['clave'])})</b>\n"
            f"<b>Sec:</b> {html.escape(f['seccion'])} | "
            f"<b>Lugares:</b> {html.escape(str(f['disponibles']))}/{html.escape(str(f['cup']))} | "
            f"<b>Cambio:</b> {html.escape(f['cambio'])}\n"
            f"<b>Profesor:</b> {html.escape(f['profesor'])}"
        )
    return bloques
