import asyncio
from datetime import datetime
import html
from typing import Any, Optional

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from handlers.common import AppContext, editar_o_enviar
from handlers.states import FiltroLegacyStates
from ui.keyboards import (
    BTN_FAVORITOS,
    kb_lista_materias,
    kb_quitar_favoritos,
    kb_tabla_favoritos,
)
from ui.tables import generar_bloques_favoritos_html, generar_tabla_favoritos_md

router = Router(name="favoritos")


async def _construir_datos_tabla_favoritos(
    ctx: AppContext, user_id: int, perfil: dict[str, Any]
) -> tuple[list[dict[str, Any]], str, Optional[str]]:
    """
    Consulta SIIAU en paralelo para todas las materias con ⭐ favoritos del usuario
    y calcula el delta contra su ultima lectura.
    """
    ciclo, cu = perfil.get("ciclo", ""), perfil.get("cu", "")
    fav_map: dict[str, list[str]] = perfil.get("nrcs_favoritos", {})
    claves_con_favs = [cl for cl, nrcs in fav_map.items() if nrcs]

    if not claves_con_favs or not ciclo or not cu:
        return [], datetime.now().strftime("%H:%M:%S"), None

    resultados = await asyncio.gather(
        *(ctx.siiau_client.buscar_materia(ciclo, cu, cl) for cl in claves_con_favs),
        return_exceptions=True,
    )

    cursos_vivos: dict[str, dict[str, dict[str, Any]]] = {}
    for cl, res in zip(claves_con_favs, resultados):
        if isinstance(res, Exception) or res is None:
            cursos_vivos[cl] = ctx.monitor.estado_global.get((ciclo, cu, cl), {})
        else:
            ctx.monitor.poblar_estado_inicial(ciclo, cu, cl, res)
            cursos_vivos[cl] = {c["nrc"]: c for c in res}

    prev_snap = ctx.fav_snapshots.get(user_id, {})
    hora_anterior = ctx.fav_ultima_hora.get(user_id)
    nuevo_snap: dict[str, int] = {}

    filas: list[dict[str, Any]] = []
    for cl in claves_con_favs:
        mapa_cl = cursos_vivos.get(cl, {})
        for nrc in fav_map.get(cl, []):
            curso = mapa_cl.get(nrc)
            if not curso:
                filas.append(
                    {
                        "nrc": nrc,
                        "clave": cl,
                        "materia": ctx.monitor.nombres_materias.get((ciclo, cu, cl), cl),
                        "seccion": "-",
                        "cup": "-",
                        "disponibles": "N/D",
                        "cambio": "-",
                        "profesor": "Sin datos en SIIAU",
                    }
                )
                continue

            disp_raw = str(curso["disponibles"])
            try:
                disp_int = int(disp_raw)
                nuevo_snap[nrc] = disp_int
                if nrc in prev_snap:
                    diff = disp_int - prev_snap[nrc]
                    if diff == 0:
                        cambio = "="
                    elif diff > 0:
                        cambio = f"+{diff}"
                    else:
                        cambio = str(diff)
                else:
                    cambio = "-"
            except ValueError:
                cambio = "-"

            filas.append(
                {
                    "nrc": nrc,
                    "clave": cl,
                    "materia": curso["materia"],
                    "seccion": curso["seccion"],
                    "cup": curso["cup"],
                    "disponibles": disp_raw,
                    "cambio": cambio,
                    "profesor": curso["profesor"],
                }
            )

    hora_actual = datetime.now().strftime("%H:%M:%S")
    ctx.fav_snapshots[user_id] = nuevo_snap
    ctx.fav_ultima_hora[user_id] = hora_actual
    return filas, hora_actual, hora_anterior


async def _enviar_tabla_favoritos(
    ctx: AppContext, chat_id: int, user_id: int
) -> None:
    perfil = ctx.storage.obtener_perfil(user_id, reactivar=True)
    filas, hora_actual, hora_anterior = await _construir_datos_tabla_favoritos(
        ctx, user_id, perfil
    )

    if not filas:
        await ctx.tg.send_message(
            chat_id=chat_id,
            text=(
                "<b>⭐ Favoritos</b>\n\n"
                "No tienes secciones marcadas como favoritas todavia.\n"
                "Abre una materia en <b>Mis materias</b> -> <b>Gestionar NRCs</b> y marca tus secciones con ⭐."
            ),
        )
        return

    md = generar_tabla_favoritos_md(filas, hora_actual, hora_anterior)
    bloques = generar_bloques_favoritos_html(filas, hora_actual, hora_anterior)
    await ctx.notificador.enviar_tabla_o_html(
        chat_id=chat_id,
        markdown_text=md,
        bloques_html=bloques,
        reply_markup=kb_tabla_favoritos(filas),
    )


@router.message(F.text == BTN_FAVORITOS)
@router.message(Command("favoritos"))
async def cmd_favoritos(message: Message, state: FSMContext, ctx: AppContext) -> None:
    await state.clear()
    user_id = message.from_user.id
    perfil = ctx.storage.obtener_perfil(user_id, reactivar=True)
    if not perfil.get("onboarded"):
        await message.answer("Primero configura tu Centro Universitario y Ciclo con /start.")
        return

    ctx.notificador.log_admin("Abrio tabla de ⭐ Favoritos", message)
    await _enviar_tabla_favoritos(ctx, message.chat.id, user_id)


@router.callback_query(F.data == "fav:ref")
async def cb_refrescar_favoritos(callback: CallbackQuery, ctx: AppContext) -> None:
    user_id = callback.from_user.id
    chat_id = callback.message.chat.id
    perfil = ctx.storage.obtener_perfil(user_id, reactivar=True)
    await callback.answer("Actualizando cupos...")

    filas, hora_actual, hora_anterior = await _construir_datos_tabla_favoritos(
        ctx, user_id, perfil
    )
    if not filas:
        await ctx.tg.send_message(chat_id, "Ya no tienes secciones en ⭐ Favoritos.")
        return

    md = generar_tabla_favoritos_md(filas, hora_actual, hora_anterior)
    bloques = generar_bloques_favoritos_html(filas, hora_actual, hora_anterior)
    await ctx.notificador.actualizar_tabla_o_reenviar(
        chat_id=chat_id,
        message_id=callback.message.message_id,
        markdown_text=md,
        bloques_html=bloques,
        reply_markup=kb_tabla_favoritos(filas),
    )
    ctx.notificador.log_admin("Refresco tabla de ⭐ Favoritos", callback)


async def _construir_pares_favoritos(
    ctx: AppContext, perfil: dict[str, Any]
) -> list[tuple[str, str, Optional[dict[str, Any]]]]:
    ciclo, cu = perfil.get("ciclo", ""), perfil.get("cu", "")
    pares: list[tuple[str, str, Optional[dict[str, Any]]]] = []
    for clave, lista in perfil.get("nrcs_favoritos", {}).items():
        cursos_map = await ctx.monitor.asegurar_datos_materia(ciclo, cu, clave)
        for nrc in lista:
            pares.append((clave, nrc, cursos_map.get(nrc)))
    return pares


@router.callback_query(F.data == "fav:manage")
async def cb_gestionar_quitar_favoritos(callback: CallbackQuery, ctx: AppContext) -> None:
    perfil = ctx.storage.obtener_perfil(callback.from_user.id, reactivar=True)
    pares = await _construir_pares_favoritos(ctx, perfil)
    if not pares:
        await callback.answer("Tu lista de favoritos esta vacia.", show_alert=True)
        return

    await ctx.tg.send_message(
        chat_id=callback.message.chat.id,
        text="<b>Quitar favoritos</b>\nSelecciona el NRC que deseas quitar de ⭐ Favoritos:",
        reply_markup=kb_quitar_favoritos(pares),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("fav:rm:"))
async def cb_quitar_uno_favorito(callback: CallbackQuery, ctx: AppContext) -> None:
    _, _, clave, nrc = callback.data.split(":", 3)
    user_id = callback.from_user.id
    perfil = ctx.storage.obtener_perfil(user_id, reactivar=True)
    fav_map = perfil.get("nrcs_favoritos", {})

    if clave in fav_map and nrc in fav_map[clave]:
        fav_map[clave].remove(nrc)
        if not fav_map[clave]:
            fav_map.pop(clave, None)
        ctx.storage.actualizar_perfil(user_id, perfil)
        ctx.fav_snapshots.get(user_id, {}).pop(nrc, None)
        ctx.notificador.log_admin(f"Quito favorito {clave}/{nrc}", callback)
        await callback.answer(f"NRC {nrc} quitado de favoritos.")
    else:
        await callback.answer("Ese NRC ya no estaba en favoritos.")

    pares = await _construir_pares_favoritos(ctx, perfil)
    texto = (
        "<b>Quitar favoritos</b>\nSelecciona el NRC que deseas quitar:"
        if pares
        else "Tu lista de ⭐ Favoritos ha quedado vacia."
    )
    await editar_o_enviar(
        ctx,
        callback.message.chat.id,
        callback.message.message_id,
        texto,
        reply_markup=kb_quitar_favoritos(pares),
    )


@router.callback_query(F.data == "fav:clear")
async def cb_vaciar_favoritos(callback: CallbackQuery, ctx: AppContext) -> None:
    user_id = callback.from_user.id
    perfil = ctx.storage.obtener_perfil(user_id, reactivar=True)
    perfil["nrcs_favoritos"] = {}
    ctx.storage.actualizar_perfil(user_id, perfil)
    ctx.fav_snapshots.pop(user_id, None)
    ctx.notificador.log_admin("Vacio su lista de favoritos", callback)

    await editar_o_enviar(
        ctx,
        callback.message.chat.id,
        callback.message.message_id,
        "Se vaciaron todos tus ⭐ favoritos.",
    )
    await callback.answer("Favoritos vaciados.")


@router.callback_query(F.data == "fav:back")
async def cb_volver_tabla_favoritos(callback: CallbackQuery, ctx: AppContext) -> None:
    await callback.answer("Cargando tabla...")
    await ctx.tg.delete_message(callback.message.chat.id, callback.message.message_id)
    await _enviar_tabla_favoritos(ctx, callback.message.chat.id, callback.from_user.id)


# --- ATAJOS HEREDADOS (/priorizar, /despriorizar, /ignorar, /designorar) ---
@router.message(Command("priorizar"))
async def cmd_priorizar_atajo(
    message: Message, state: FSMContext, ctx: AppContext
) -> None:
    perfil = ctx.storage.obtener_perfil(message.from_user.id, reactivar=True)
    if not perfil["materias"]:
        await message.answer("No tienes materias registradas. Usa /agregar primero.")
        return
    await state.set_state(FiltroLegacyStates.esperando_nrc_prio)
    await ctx.tg.send_message(
        chat_id=message.chat.id,
        text="Selecciona una materia para gestionar sus NRCs, o escribe directamente el NRC a priorizar:",
        reply_markup=kb_lista_materias(
            perfil, ctx.monitor.nombres_materias, prefijo="mat:tbl"
        ),
    )


@router.message(FiltroLegacyStates.esperando_nrc_prio)
async def msg_priorizar_nrc_txt(
    message: Message, state: FSMContext, ctx: AppContext
) -> None:
    if not message.text or message.text.startswith("/"):
        await state.clear()
        return
    nrc = message.text.strip()
    if not nrc.isdigit():
        await message.answer("El NRC debe contener solo numeros.")
        return

    user_id = message.from_user.id
    perfil = ctx.storage.obtener_perfil(user_id, reactivar=True)
    ciclo, cu = perfil.get("ciclo", ""), perfil.get("cu", "")
    for cl in perfil["materias"]:
        await ctx.monitor.asegurar_datos_materia(ciclo, cu, cl)

    clave = ctx.monitor.buscar_clave_de_nrc(ciclo, cu, nrc, perfil["materias"])
    await state.clear()
    if not clave:
        await message.answer(
            f"No encontre el NRC <code>{html.escape(nrc)}</code> en tus materias."
        )
        return

    lista = perfil.setdefault("nrcs_prioridad", {}).setdefault(clave, [])
    if nrc not in lista:
        lista.append(nrc)
    if nrc in perfil["nrcs_ignorados"]:
        perfil["nrcs_ignorados"].remove(nrc)
    ctx.storage.actualizar_perfil(user_id, perfil)
    ctx.notificador.log_admin(f"Atajo /priorizar texto: {clave}/{nrc}", message)
    await message.answer(
        f"NRC <code>{html.escape(nrc)}</code> priorizado solo para <b>{html.escape(clave)}</b>."
    )


@router.message(Command("despriorizar"))
async def cmd_despriorizar_atajo(message: Message, ctx: AppContext) -> None:
    user_id = message.from_user.id
    perfil = ctx.storage.obtener_perfil(user_id, reactivar=True)
    if not perfil.get("nrcs_prioridad"):
        await message.answer("No tienes NRCs priorizados.")
        return
    perfil["nrcs_prioridad"] = {}
    ctx.storage.actualizar_perfil(user_id, perfil)
    ctx.notificador.log_admin("Atajo /despriorizar (vacio prioridades)", message)
    await message.answer(
        "Se quitaron todas las restricciones de prioridad. Volveras a recibir avisos de todas las secciones."
    )


@router.message(Command("ignorar"))
async def cmd_ignorar_atajo(
    message: Message, state: FSMContext, ctx: AppContext
) -> None:
    perfil = ctx.storage.obtener_perfil(message.from_user.id, reactivar=True)
    if not perfil["materias"]:
        await message.answer("No tienes materias registradas. Usa /agregar primero.")
        return
    await state.set_state(FiltroLegacyStates.esperando_nrc_ign)
    await ctx.tg.send_message(
        chat_id=message.chat.id,
        text="Selecciona una materia para silenciar secciones, o escribe directamente el NRC:",
        reply_markup=kb_lista_materias(
            perfil, ctx.monitor.nombres_materias, prefijo="mat:tbl"
        ),
    )


@router.message(FiltroLegacyStates.esperando_nrc_ign)
async def msg_ignorar_nrc_txt(
    message: Message, state: FSMContext, ctx: AppContext
) -> None:
    if not message.text or message.text.startswith("/"):
        await state.clear()
        return
    nrc = message.text.strip()
    if not nrc.isdigit():
        await message.answer("El NRC debe contener solo numeros.")
        return

    user_id = message.from_user.id
    perfil = ctx.storage.obtener_perfil(user_id, reactivar=True)
    ciclo, cu = perfil.get("ciclo", ""), perfil.get("cu", "")
    for cl in perfil["materias"]:
        await ctx.monitor.asegurar_datos_materia(ciclo, cu, cl)

    clave = ctx.monitor.buscar_clave_de_nrc(ciclo, cu, nrc, perfil["materias"])
    await state.clear()
    if not clave:
        await message.answer(
            f"No encontre el NRC <code>{html.escape(nrc)}</code> en tus materias."
        )
        return

    if nrc not in perfil["nrcs_ignorados"]:
        perfil["nrcs_ignorados"].append(nrc)
    ctx.storage.actualizar_perfil(user_id, perfil)
    ctx.notificador.log_admin(f"Atajo /ignorar texto: {clave}/{nrc}", message)
    await message.answer(f"NRC <code>{html.escape(nrc)}</code> silenciado.")


@router.message(Command("designorar"))
async def cmd_designorar_atajo(message: Message, ctx: AppContext) -> None:
    user_id = message.from_user.id
    perfil = ctx.storage.obtener_perfil(user_id, reactivar=True)
    if not perfil.get("nrcs_ignorados"):
        await message.answer("Tu lista de secciones silenciadas esta vacia.")
        return
    perfil["nrcs_ignorados"] = []
    ctx.storage.actualizar_perfil(user_id, perfil)
    ctx.notificador.log_admin("Atajo /designorar (vacio silenciados)", message)
    await message.answer("Se restauraron todas las secciones silenciadas.")
