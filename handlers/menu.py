import html

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from deeplink import construir_deeplink
from handlers.common import AppContext, editar_o_enviar, enviar_panel_anclado
from ui.keyboards import BTN_CONFIG, btn, inline_kb, kb_compartir
from ui.texts import texto_ayuda

router = Router(name="menu")


@router.message(F.text == BTN_CONFIG)
async def msg_abrir_panel(
    message: Message, state: FSMContext, ctx: AppContext
) -> None:
    await state.clear()
    user_id = message.from_user.id
    perfil = ctx.storage.obtener_perfil(user_id, reactivar=True)
    if not perfil.get("onboarded"):
        await message.answer("Primero configura tu Centro Universitario y Ciclo con /start.")
        return
    ctx.notificador.log_admin("Abrio Configuracion desde barra inferior", message)
    await enviar_panel_anclado(ctx, message.chat.id, user_id)


@router.callback_query(F.data == "menu:panel")
async def cb_volver_panel(
    callback: CallbackQuery, state: FSMContext, ctx: AppContext
) -> None:
    await state.clear()
    await enviar_panel_anclado(ctx, callback.message.chat.id, callback.from_user.id)
    await callback.answer()


@router.message(Command("help"))
async def cmd_help(message: Message, ctx: AppContext) -> None:
    ctx.storage.obtener_perfil(message.from_user.id, reactivar=True)
    ctx.notificador.log_admin("Consulto /help", message)
    await ctx.tg.send_message(chat_id=message.chat.id, text=texto_ayuda())


@router.callback_query(F.data == "menu:help")
async def cb_menu_help(callback: CallbackQuery, ctx: AppContext) -> None:
    ctx.notificador.log_admin("Abrio Ayuda desde Configuracion", callback)
    await editar_o_enviar(
        ctx,
        callback.message.chat.id,
        callback.message.message_id,
        texto_ayuda(),
        reply_markup=inline_kb(
            [[btn("Volver a Configuración", callback_data="menu:panel", style="primary")]]
        ),
    )
    await callback.answer()


@router.callback_query(F.data == "menu:pausa")
async def cb_menu_pausa(callback: CallbackQuery, ctx: AppContext) -> None:
    user_id = callback.from_user.id
    perfil = ctx.storage.obtener_perfil(user_id, reactivar=True)
    perfil["pausado"] = not perfil.get("pausado", False)
    ctx.storage.actualizar_perfil(user_id, perfil)

    ctx.notificador.log_admin(
        "Pauso avisos desde Configuracion" if perfil["pausado"] else "Reanudo avisos desde Configuracion",
        callback,
    )
    await enviar_panel_anclado(ctx, callback.message.chat.id, user_id)
    await callback.answer(
        "Notificaciones pausadas." if perfil["pausado"] else "Notificaciones reanudadas."
    )


@router.message(Command("pausa"))
async def cmd_pausa(message: Message, ctx: AppContext) -> None:
    perfil = ctx.storage.obtener_perfil(message.from_user.id, reactivar=True)
    if perfil.get("pausado"):
        await message.answer("Tus notificaciones ya estaban en pausa. Usa /reanudar para activarlas.")
        return
    perfil["pausado"] = True
    ctx.storage.actualizar_perfil(message.from_user.id, perfil)
    ctx.notificador.log_admin("Ejecuto /pausa", message)
    await message.answer(
        "<b>Notificaciones pausadas.</b>\n"
        "Tus materias y favoritos se conservan. Usa /reanudar para volver a recibir avisos."
    )


@router.message(Command("reanudar"))
async def cmd_reanudar(message: Message, ctx: AppContext) -> None:
    perfil = ctx.storage.obtener_perfil(message.from_user.id, reactivar=True)
    if not perfil.get("pausado"):
        await message.answer("Tus notificaciones ya estaban activas.")
        return
    perfil["pausado"] = False
    ctx.storage.actualizar_perfil(message.from_user.id, perfil)
    ctx.notificador.log_admin("Ejecuto /reanudar", message)
    await message.answer("<b>Notificaciones reanudadas.</b> Volveras a recibir avisos en tiempo real.")


@router.callback_query(F.data == "menu:share")
async def cb_menu_share(callback: CallbackQuery, ctx: AppContext) -> None:
    perfil = ctx.storage.obtener_perfil(callback.from_user.id, reactivar=True)
    cu = perfil.get("cu") or "D"
    ciclo = perfil.get("ciclo") or ctx.catalogo.ciclo_mas_reciente()
    materias = perfil.get("materias", [])

    url, incluidas, omitidas = construir_deeplink(ctx.bot_username, cu, ciclo, materias)
    nom_cu = ctx.catalogo.nombre_centro(cu)
    nom_ciclo = ctx.catalogo.nombre_ciclo(ciclo)

    if incluidas:
        claves_str = ", ".join(incluidas)
        texto_share = f"Sigue cupos en SIIAU ({nom_cu} - {nom_ciclo}) para: {claves_str}"
        detalle = (
            f"<b>Centro:</b> {html.escape(nom_cu)} ({html.escape(cu)})\n"
            f"<b>Ciclo:</b> {html.escape(nom_ciclo)}\n"
            f"<b>Materias incluidas ({len(incluidas)}):</b> "
            + ", ".join(f"<code>{html.escape(c)}</code>" for c in incluidas)
        )
    else:
        texto_share = f"Sigue cupos en tiempo real de SIIAU ({nom_cu} - {nom_ciclo}):"
        detalle = (
            f"<b>Centro:</b> {html.escape(nom_cu)} ({html.escape(cu)})\n"
            f"<b>Ciclo:</b> {html.escape(nom_ciclo)}"
        )

    nota_omitidas = ""
    if omitidas:
        nota_omitidas = (
            "\n<i>Por el limite de 64 caracteres de Telegram no cupieron: "
            + ", ".join(html.escape(c) for c in omitidas)
            + "</i>"
        )

    ctx.notificador.log_admin(
        f"Compartio enlace ({cu}/{ciclo}, {len(incluidas)} materias)", callback
    )
    await ctx.tg.send_message(
        chat_id=callback.message.chat.id,
        text=(
            "<b>Compartir mis materias</b>\n\n"
            f"{detalle}{nota_omitidas}\n\n"
            f"<code>{html.escape(url)}</code>"
        ),
        reply_markup=kb_compartir(url, texto_share),
    )
    await callback.answer()


@router.message(Command("estado"))
async def cmd_estado(message: Message, ctx: AppContext) -> None:
    perfil = ctx.storage.obtener_perfil(message.from_user.id, reactivar=True)
    ctx.notificador.log_admin("Consulto /estado", message)

    ciclo = perfil.get("ciclo", "")
    cu = perfil.get("cu", "")
    if not ciclo or not cu:
        await message.answer("Primero configura tu centro y ciclo con /start.")
        return

    estado_alertas = "Pausadas (usa /reanudar)" if perfil.get("pausado") else "Activas"
    bloques = [
        "<b>ESTADO ACTUAL</b>\n"
                f"<b>Centro:</b> {html.escape(ctx.catalogo.nombre_centro(cu))} ({html.escape(cu)})\n"
        f"<b>Ciclo:</b> {html.escape(ctx.catalogo.nombre_ciclo(ciclo))}\n"
        f"<b>Notificaciones:</b> {estado_alertas}"
            ]

    if not perfil["materias"]:
        bloques.append("No tienes materias en seguimiento. Usa Agregar para comenzar.")
        await ctx.notificador.enviar_texto_largo_html(message.chat.id, bloques)
        return

    ignorados = set(perfil.get("nrcs_ignorados", []))

    for clave in perfil["materias"]:
        cursos_map = await ctx.monitor.asegurar_datos_materia(ciclo, cu, clave)
        nombre = ctx.monitor.nombres_materias.get((ciclo, cu, clave), clave)
        prios = ctx.storage.obtener_prioridades(perfil, clave)
        favs = set(ctx.storage.obtener_favoritos(perfil, clave))

        partes = []
        if prios:
            partes.append(f"Solo {len(prios)} priorizado(s)")
        else:
            ign_cnt = sum(1 for n in cursos_map if n in ignorados)
            partes.append(f"Todos excepto {ign_cnt} silenciado(s)" if ign_cnt else "Todos")
        if favs:
            partes.append(f"⭐ {len(favs)} favorito(s)")

        lineas = [
            f"<b>{html.escape(nombre)} ({html.escape(clave)})</b>",
            f"<b>Filtro:</b> {' | '.join(partes)}",
        ]

        if not cursos_map:
            lineas.append("<i>Sin datos de secciones aun.</i>")
        else:
            cursos_ord = sorted(
                cursos_map.values(),
                key=lambda c: (0 if c["nrc"] in favs else 1, c["seccion"], c["nrc"]),
            )
            ocultos_p = 0
            ocultos_i = 0
            for c in cursos_ord:
                nrc = c["nrc"]
                if prios and nrc not in prios:
                    ocultos_p += 1
                    continue
                if not prios and nrc in ignorados:
                    ocultos_i += 1
                    continue
                marcas = []
                if nrc in favs:
                    marcas.append("⭐")
                if nrc in prios:
                    marcas.append("[P]")
                pref = f"{' '.join(marcas)} " if marcas else "• "
                lineas.append(
                    f"{pref}<code>{html.escape(nrc)}</code> | <b>Sec {html.escape(c['seccion'])}</b> | "
                    f"DIS {html.escape(c['disponibles'])}/{html.escape(c['cup'])}\n"
                    f"  {html.escape(c['profesor'])}"
                )
            if ocultos_p:
                lineas.append(f"<i>(+{ocultos_p} seccion(es) ocultas por prioridad)</i>")
            if ocultos_i:
                lineas.append(f"<i>(+{ocultos_i} seccion(es) silenciadas)</i>")

        bloques.append("" + "\n".join(lineas) + "")

    await ctx.notificador.enviar_texto_largo_html(message.chat.id, bloques)
