import asyncio
import html

from aiogram import F, Router
from aiogram.filters import CommandObject, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from config import ADMIN_CHAT_ID, MAX_MATERIAS_POR_USUARIO
from deeplink import parsear_claves, parsear_payload_start
from handlers.common import AppContext, editar_o_enviar, enviar_panel_anclado
from handlers.states import ConfigStates, OnboardingStates
from ui.keyboards import (
    btn,
    inline_kb,
    kb_barra_inferior,
    kb_centros,
    kb_ciclos,
    kb_confirmar_deeplink,
)
from ui.texts import texto_bienvenida

router = Router(name="onboarding")


async def agregar_claves_en_lote(
    ctx: AppContext, user_id: int, perfil: dict, claves: list[str]
) -> tuple[list[tuple[str, str, list[dict]]], list[str]]:
    """Consulta SIIAU en paralelo y agrega claves al perfil del usuario."""
    ciclo, cu = perfil.get("ciclo", ""), perfil.get("cu", "")
    es_admin = bool(ADMIN_CHAT_ID and str(user_id) == str(ADMIN_CHAT_ID))

    por_consultar: list[str] = []
    lineas_resumen: list[str] = []
    disponibles_cupo = (
        999 if es_admin else max(0, MAX_MATERIAS_POR_USUARIO - len(perfil["materias"]))
    )

    for cl in claves:
        if cl in perfil["materias"]:
            lineas_resumen.append(f"• <code>{html.escape(cl)}</code>: ya estaba en tu lista.")
        elif len(por_consultar) >= disponibles_cupo:
            lineas_resumen.append(
                f"• <code>{html.escape(cl)}</code>: omitida por limite de {MAX_MATERIAS_POR_USUARIO} materias."
            )
        else:
            por_consultar.append(cl)

    agregadas: list[tuple[str, str, list[dict]]] = []
    if por_consultar:
        resultados = await asyncio.gather(
            *(ctx.siiau_client.buscar_materia(ciclo, cu, cl) for cl in por_consultar),
            return_exceptions=True,
        )
        for cl, res in zip(por_consultar, resultados):
            if isinstance(res, Exception) or res is None:
                lineas_resumen.append(
                    f"• <code>{html.escape(cl)}</code>: error de conexion con SIIAU."
                )
                continue
            if not res:
                lineas_resumen.append(
                    f"• <code>{html.escape(cl)}</code>: sin registros en {html.escape(ctx.catalogo.nombre_ciclo(ciclo))}."
                )
                continue
            ctx.monitor.poblar_estado_inicial(ciclo, cu, cl, res)
            perfil["materias"].append(cl)
            nombre = res[0]["materia"]
            agregadas.append((cl, nombre, res))
            lineas_resumen.append(
                f"• <code>{html.escape(cl)}</code> ({html.escape(nombre)}): agregada ({len(res)} secciones)."
            )

        ctx.storage.actualizar_perfil(user_id, perfil)

    return agregadas, lineas_resumen


@router.message(CommandStart())
async def cmd_start(
    message: Message, command: CommandObject, state: FSMContext, ctx: AppContext
) -> None:
    await state.clear()
    user_id = message.from_user.id
    chat_id = message.chat.id
    perfil = ctx.storage.obtener_perfil(user_id, reactivar=True)
    datos_link = parsear_payload_start(command.args)

    ctx.notificador.log_admin(
        f"Ejecuto /start (args={command.args or 'ninguno'})", message
    )

    # Caso 1: Deep link con Centro y Ciclo (y opcionalmente varias claves)
    if datos_link.get("cu") and datos_link.get("ciclo"):
        cu_link = str(datos_link["cu"])
        ciclo_link = str(datos_link["ciclo"])
        claves_link = list(datos_link.get("claves", []))  # type: ignore

        ctx.pending_deeplinks[user_id] = {
            "cu": cu_link,
            "ciclo": ciclo_link,
            "claves": claves_link,
        }

        es_viejo = ctx.catalogo.es_ciclo_desactualizado(ciclo_link)
        reciente = ctx.catalogo.ciclo_mas_reciente()
        nom_rec = ctx.catalogo.nombre_ciclo(reciente)
        nom_link = ctx.catalogo.nombre_ciclo(ciclo_link)
        nom_cu = ctx.catalogo.nombre_centro(cu_link)

        claves_txt = (
            "\n<b>Materias incluidas:</b> "
            + ", ".join(f"<code>{html.escape(c)}</code>" for c in claves_link)
            if claves_link
            else ""
        )

        aviso_ciclo = ""
        if es_viejo:
            aviso_ciclo = (
                f"\n\n<b>Atencion:</b> el enlace usa el ciclo <b>{html.escape(nom_link)}</b>, "
                f"pero ya existe un ciclo mas reciente (<b>{html.escape(nom_rec)}</b>)."
            )

        aviso_cambio = ""
        if perfil.get("onboarded") and (
            perfil.get("cu") != cu_link or perfil.get("ciclo") != ciclo_link
        ):
            aviso_cambio = (
                "\n<i>Nota: cambiar de centro o ciclo reemplazara tu lista actual de materias.</i>"
            )

        await ctx.tg.send_message(
            chat_id=chat_id,
            text=(
                "<b>Enlace compartido recibido</b>\n\n"
                                f"<b>Centro:</b> {html.escape(nom_cu)} ({html.escape(cu_link)})\n"
                f"<b>Ciclo del enlace:</b> {html.escape(nom_link)}"
                f"{claves_txt}"
                                f"{aviso_ciclo}"
                f"{aviso_cambio}"
            ),
            reply_markup=kb_confirmar_deeplink(
                es_desactualizado=es_viejo,
                nombre_reciente=nom_rec,
                nombre_link=nom_link,
                num_claves=len(claves_link),
            ),
        )
        return

    # Caso 2: Usuario nuevo (bienvenida guiada)
    if not perfil.get("onboarded") or not perfil.get("cu") or not perfil.get("ciclo"):
        claves_pend = list(datos_link.get("claves", []))  # type: ignore
        if claves_pend:
            await state.update_data(claves_pendientes=claves_pend)
        await state.set_state(OnboardingStates.seleccionando_centro)
        centros = list(ctx.catalogo.centros.items())
        await ctx.tg.send_message(
            chat_id=chat_id,
            text=texto_bienvenida(),
            reply_markup=kb_centros(centros, prefijo="onb", pagina=0),
        )
        return

    # Caso 3: Usuario existente -> asegura barra inferior y muestra panel abajo
    await ctx.tg.send_message(
        chat_id=chat_id,
        text="Barra de navegacion activa.",
        reply_markup=kb_barra_inferior(),
        disable_notification=True,
    )

    nota = ""
    claves_link = list(datos_link.get("claves", []))  # type: ignore
    if claves_link:
        _, resumen = await agregar_claves_en_lote(ctx, user_id, perfil, claves_link)
        nota = "<b>Claves del enlace:</b>\n" + "\n".join(resumen)
        ctx.notificador.log_admin(
            f"Deep link de claves ({', '.join(claves_link)})", message
        )

    await enviar_panel_anclado(ctx, chat_id, user_id, nota_extra=nota)


@router.callback_query(F.data.startswith("dl:"))
async def cb_deeplink_decision(callback: CallbackQuery, ctx: AppContext) -> None:
    accion = callback.data.split(":", 1)[1]
    user_id = callback.from_user.id
    chat_id = callback.message.chat.id

    pendiente = ctx.pending_deeplinks.pop(user_id, None)
    if accion == "cancel" or not pendiente:
        await editar_o_enviar(
            ctx, chat_id, callback.message.message_id, "Enlace cancelado."
        )
        await callback.answer("Cancelado.")
        return

    cu = pendiente["cu"]
    ciclo = (
        ctx.catalogo.ciclo_mas_reciente()
        if accion == "latest"
        else pendiente["ciclo"]
    )
    claves = pendiente.get("claves", [])

    perfil = ctx.storage.obtener_perfil(user_id, reactivar=True)
    if perfil.get("cu") and (perfil["cu"] != cu or perfil["ciclo"] != ciclo):
        perfil["materias"] = []
        perfil["nrcs_favoritos"] = {}
        perfil["nrcs_prioridad"] = {}
        perfil["nrcs_ignorados"] = []
        ctx.fav_snapshots.pop(user_id, None)

    perfil["cu"] = cu
    perfil["ciclo"] = ciclo
    perfil["onboarded"] = True
    ctx.storage.actualizar_perfil(user_id, perfil)

    await callback.answer("Aplicando enlace...")
    await editar_o_enviar(
        ctx,
        chat_id,
        callback.message.message_id,
        "Configuracion aplicada. Consultando materias..." if claves else "Configuracion aplicada.",
    )

    nota = ""
    if claves:
        _, resumen = await agregar_claves_en_lote(ctx, user_id, perfil, claves)
        nota = "<b>Resultado del enlace:</b>\n" + "\n".join(resumen)

    ctx.notificador.log_admin(
        f"Acepto deep link ({cu}/{ciclo}, {len(claves)} claves)", callback
    )
    await ctx.tg.send_message(
        chat_id=chat_id,
        text="Barra de navegacion activa.",
        reply_markup=kb_barra_inferior(),
        disable_notification=True,
    )
    await enviar_panel_anclado(ctx, chat_id, user_id, nota_extra=nota)


# --- FLUJO ONBOARDING ---
@router.callback_query(F.data.startswith("onb:cu:"))
async def cb_onb_pagina_cu(callback: CallbackQuery, ctx: AppContext) -> None:
    pagina = int(callback.data.split(":")[2])
    centros = list(ctx.catalogo.centros.items())
    await editar_o_enviar(
        ctx,
        callback.message.chat.id,
        callback.message.message_id,
        texto_bienvenida(),
        reply_markup=kb_centros(centros, prefijo="onb", pagina=pagina),
    )
    await callback.answer()


@router.message(OnboardingStates.seleccionando_centro)
async def msg_onb_buscar_centro(message: Message, ctx: AppContext) -> None:
    if not message.text or message.text.startswith("/"):
        return
    coincidencias = ctx.catalogo.buscar_centros(message.text)
    if not coincidencias:
        await message.answer(
            "No encontre un centro con ese texto. Intenta otra palabra o usa los botones."
        )
        return
    await ctx.tg.send_message(
        chat_id=message.chat.id,
        text=f"Centros encontrados para <b>{html.escape(message.text.strip())}</b>:",
        reply_markup=kb_centros(coincidencias, prefijo="onb", pagina=0),
    )


@router.callback_query(F.data.startswith("onb:scu:"))
async def cb_onb_elegir_cu(
    callback: CallbackQuery, state: FSMContext, ctx: AppContext
) -> None:
    cu = callback.data.split(":", 2)[2]
    await state.update_data(cu_temp=cu)
    nom_cu = ctx.catalogo.nombre_centro(cu)
    ctx.notificador.log_admin(f"Onboarding: selecciono centro {cu} ({nom_cu})", callback)
    await editar_o_enviar(
        ctx,
        callback.message.chat.id,
        callback.message.message_id,
        f"<b>Paso 1 de 2 completado</b>\nCentro: <b>{html.escape(nom_cu)}</b>\n\n"
        "Ahora selecciona el <b>ciclo escolar</b>:",
        reply_markup=kb_ciclos(ctx.catalogo, prefijo="onb"),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("onb:scic:"))
async def cb_onb_elegir_ciclo(
    callback: CallbackQuery, state: FSMContext, ctx: AppContext
) -> None:
    ciclo = callback.data.split(":", 2)[2]
    data = await state.get_data()
    cu = data.get("cu_temp") or "D"
    claves_pend = data.get("claves_pendientes", [])

    user_id = callback.from_user.id
    chat_id = callback.message.chat.id
    perfil = ctx.storage.obtener_perfil(user_id, reactivar=True)
    perfil["cu"] = cu
    perfil["ciclo"] = ciclo
    perfil["onboarded"] = True
    ctx.storage.actualizar_perfil(user_id, perfil)
    ctx.notificador.log_admin(f"Onboarding completado: CU={cu}, Ciclo={ciclo}", callback)

    if claves_pend:
        await state.clear()
        _, resumen = await agregar_claves_en_lote(ctx, user_id, perfil, claves_pend)
        await ctx.tg.send_message(
            chat_id=chat_id,
            text="Configuracion lista. Usa la barra fija de abajo para navegar.",
            reply_markup=kb_barra_inferior(),
        )
        await enviar_panel_anclado(
            ctx,
            chat_id,
            user_id,
            nota_extra="<b>Resultado del enlace:</b>\n" + "\n".join(resumen),
        )
        await callback.answer("Listo.")
        return

    await state.set_state(OnboardingStates.esperando_primera_clave)
    await editar_o_enviar(
        ctx,
        chat_id,
        callback.message.message_id,
        f"<b>Centro y ciclo guardados</b> ({html.escape(ctx.catalogo.nombre_centro(cu))} - "
        f"{html.escape(ctx.catalogo.nombre_ciclo(ciclo))}).\n\n"
        "<b>Paso final:</b> escribe la clave de tu primera materia "
        "(puedes enviar varias separadas por espacio o coma, ej. <code>IL350, I7022</code>):",
        reply_markup=inline_kb(
            [[btn("Omitir e ir al panel", callback_data="onb:skip", style="primary")]]
        ),
    )
    await callback.answer()


@router.callback_query(F.data == "onb:skip")
async def cb_onb_omitir(
    callback: CallbackQuery, state: FSMContext, ctx: AppContext
) -> None:
    await state.clear()
    chat_id = callback.message.chat.id
    user_id = callback.from_user.id
    await ctx.tg.delete_message(chat_id, callback.message.message_id)
    await ctx.tg.send_message(
        chat_id=chat_id,
        text="Configuracion lista. Usa la barra fija de abajo cuando quieras.",
        reply_markup=kb_barra_inferior(),
    )
    await enviar_panel_anclado(ctx, chat_id, user_id)
    await callback.answer()


@router.message(OnboardingStates.esperando_primera_clave)
async def msg_onb_primera_clave(
    message: Message, state: FSMContext, ctx: AppContext
) -> None:
    if not message.text:
        await message.answer("Escribe la clave de la materia como texto (ej. IL350).")
        return
    if message.text.startswith("/"):
        await state.clear()
        await message.answer("Registro cancelado. Envia tu comando de nuevo.")
        return

    claves = parsear_claves(message.text)
    await state.clear()
    user_id = message.from_user.id
    chat_id = message.chat.id
    perfil = ctx.storage.obtener_perfil(user_id, reactivar=True)

    await ctx.tg.send_message(
        chat_id=chat_id,
        text="Consultando SIIAU y activando barra inferior...",
        reply_markup=kb_barra_inferior(),
    )

    nota = ""
    if claves:
        _, resumen = await agregar_claves_en_lote(ctx, user_id, perfil, claves)
        nota = "<b>Resultado del registro:</b>\n" + "\n".join(resumen)
        ctx.notificador.log_admin(
            f"Onboarding agrego primeras claves: {', '.join(claves)}", message
        )

    await enviar_panel_anclado(ctx, chat_id, user_id, nota_extra=nota)


# --- CAMBIAR CENTRO / CICLO DESDE PANEL ---
@router.callback_query(F.data == "menu:cfg")
async def cb_config_inicio(
    callback: CallbackQuery, state: FSMContext, ctx: AppContext
) -> None:
    await state.set_state(ConfigStates.buscando_centro)
    perfil = ctx.storage.obtener_perfil(callback.from_user.id, reactivar=True)
    centros = list(ctx.catalogo.centros.items())
    await editar_o_enviar(
        ctx,
        callback.message.chat.id,
        callback.message.message_id,
        "<b>Cambiar Centro Universitario y Ciclo</b>\n"
        f"Actual: {html.escape(ctx.catalogo.nombre_centro(perfil['cu']))} - "
        f"{html.escape(ctx.catalogo.nombre_ciclo(perfil['ciclo']))}\n\n"
        "Selecciona tu Centro Universitario (o escribe su nombre/siglas en el chat).\n"
        "<i>Nota: cambiar de centro o ciclo reiniciara tu lista de materias.</i>",
        reply_markup=kb_centros(centros, prefijo="cfg", pagina=0, mostrar_volver=True),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("cfg:cu:"))
async def cb_cfg_pagina_cu(callback: CallbackQuery, ctx: AppContext) -> None:
    pagina = int(callback.data.split(":")[2])
    centros = list(ctx.catalogo.centros.items())
    await editar_o_enviar(
        ctx,
        callback.message.chat.id,
        callback.message.message_id,
        "<b>Selecciona tu Centro Universitario:</b>",
        reply_markup=kb_centros(centros, prefijo="cfg", pagina=pagina, mostrar_volver=True),
    )
    await callback.answer()


@router.message(ConfigStates.buscando_centro)
async def msg_cfg_buscar_cu(message: Message, ctx: AppContext) -> None:
    if not message.text or message.text.startswith("/"):
        return
    coinc = ctx.catalogo.buscar_centros(message.text)
    if not coinc:
        await message.answer("No encontre un centro con ese nombre. Intenta de nuevo.")
        return
    await ctx.tg.send_message(
        chat_id=message.chat.id,
        text=f"Centros encontrados para <b>{html.escape(message.text.strip())}</b>:",
        reply_markup=kb_centros(coinc, prefijo="cfg", pagina=0, mostrar_volver=True),
    )


@router.callback_query(F.data.startswith("cfg:scu:"))
async def cb_cfg_elegir_cu(
    callback: CallbackQuery, state: FSMContext, ctx: AppContext
) -> None:
    cu = callback.data.split(":", 2)[2]
    await state.update_data(cu_temp=cu)
    await editar_o_enviar(
        ctx,
        callback.message.chat.id,
        callback.message.message_id,
        f"Centro elegido: <b>{html.escape(ctx.catalogo.nombre_centro(cu))}</b>\n\n"
        "Ahora selecciona el <b>ciclo escolar</b>:",
        reply_markup=kb_ciclos(ctx.catalogo, prefijo="cfg", mostrar_volver=True),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("cfg:scic:"))
async def cb_cfg_elegir_ciclo(
    callback: CallbackQuery, state: FSMContext, ctx: AppContext
) -> None:
    ciclo = callback.data.split(":", 2)[2]
    data = await state.get_data()
    await state.clear()

    user_id = callback.from_user.id
    perfil = ctx.storage.obtener_perfil(user_id, reactivar=True)
    nuevo_cu = data.get("cu_temp") or perfil.get("cu") or "D"

    if nuevo_cu != perfil.get("cu") or ciclo != perfil.get("ciclo"):
        perfil["materias"] = []
        perfil["nrcs_favoritos"] = {}
        perfil["nrcs_prioridad"] = {}
        perfil["nrcs_ignorados"] = []
        ctx.fav_snapshots.pop(user_id, None)

    perfil["cu"] = nuevo_cu
    perfil["ciclo"] = ciclo
    perfil["onboarded"] = True
    ctx.storage.actualizar_perfil(user_id, perfil)
    ctx.notificador.log_admin(
        f"Cambio configuracion a CU={nuevo_cu}, Ciclo={ciclo}", callback
    )

    await enviar_panel_anclado(ctx, callback.message.chat.id, user_id)
    await callback.answer("Centro y ciclo actualizados.")


@router.callback_query(F.data == "cfg:latest")
async def cb_cfg_ciclo_reciente(callback: CallbackQuery, ctx: AppContext) -> None:
    user_id = callback.from_user.id
    perfil = ctx.storage.obtener_perfil(user_id, reactivar=True)
    reciente = ctx.catalogo.ciclo_mas_reciente()

    if perfil.get("ciclo") != reciente:
        perfil["ciclo"] = reciente
        perfil["materias"] = []
        perfil["nrcs_favoritos"] = {}
        perfil["nrcs_prioridad"] = {}
        perfil["nrcs_ignorados"] = []
        ctx.fav_snapshots.pop(user_id, None)
        ctx.storage.actualizar_perfil(user_id, perfil)
        ctx.notificador.log_admin(f"Actualizo al ciclo mas reciente ({reciente})", callback)

    await enviar_panel_anclado(
        ctx,
        callback.message.chat.id,
        user_id,
        nota_extra="<i>Ciclo actualizado. Usa Agregar para registrar tus materias del ciclo nuevo.</i>",
    )
    await callback.answer("Ciclo actualizado.")
