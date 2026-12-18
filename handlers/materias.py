from datetime import datetime
import html

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from config import ADMIN_CHAT_ID, MAX_MATERIAS_POR_USUARIO, SECCIONES_POR_PAGINA
from deeplink import construir_deeplink, parsear_claves
from handlers.common import AppContext, editar_o_enviar
from handlers.onboarding import agregar_claves_en_lote
from handlers.states import MateriaStates
from ui.keyboards import (
    BTN_AGREGAR,
    BTN_CONSULTAR,
    BTN_MIS_MATERIAS,
    kb_alerta,
    kb_compartir,
    kb_confirmar_eliminar,
    kb_confirmar_eliminar_todas,
    kb_gestion_nrcs,
    kb_lista_materias,
    kb_seccion_acciones,
    kb_tabla_materia,
)
from ui.tables import generar_bloques_oferta_html, generar_tabla_oferta_md
from ui.texts import texto_detalle_seccion, texto_gestion_nrcs

router = Router(name="materias")


async def _enviar_tabla_materia(
    ctx: AppContext,
    chat_id: int,
    clave: str,
    cursos: list[dict],
    esta_seguida: bool = True,
    nota: str = "",
) -> None:
    nombre = cursos[0]["materia"]
    hora = datetime.now().strftime("%H:%M:%S")
    md = generar_tabla_oferta_md(nombre, clave, cursos, hora_actualizacion=hora, nota=nota)
    bloques = generar_bloques_oferta_html(
        nombre,
        clave,
        cursos,
        hora_actualizacion=hora,
        nota_html=f"<i>{html.escape(nota)}</i>" if nota else "",
    )
    await ctx.notificador.enviar_tabla_o_html(
        chat_id=chat_id,
        markdown_text=md,
        bloques_html=bloques,
        reply_markup=kb_tabla_materia(clave, esta_seguida=esta_seguida),
    )


async def _preparar_gestion_nrcs(
    ctx: AppContext, user_id: int, clave: str, pagina: int
) -> tuple[str, dict]:
    perfil = ctx.storage.obtener_perfil(user_id, reactivar=True)
    ciclo, cu = perfil.get("ciclo", ""), perfil.get("cu", "")
    cursos_map = await ctx.monitor.asegurar_datos_materia(ciclo, cu, clave)
    nombre = ctx.monitor.nombres_materias.get((ciclo, cu, clave), clave)
    favs = set(ctx.storage.obtener_favoritos(perfil, clave))

    cursos_ord = sorted(
        cursos_map.values(),
        key=lambda c: (0 if c["nrc"] in favs else 1, c["seccion"], c["nrc"]),
    )
    total = len(cursos_ord)
    total_pags = max(1, (total + SECCIONES_POR_PAGINA - 1) // SECCIONES_POR_PAGINA)
    pagina = max(0, min(pagina, total_pags - 1))
    inicio = pagina * SECCIONES_POR_PAGINA
    fin = inicio + SECCIONES_POR_PAGINA

    texto = texto_gestion_nrcs(
        perfil, clave, nombre, cursos_ord, pagina, total_pags, inicio, fin
    )
    teclado = kb_gestion_nrcs(
        perfil, clave, cursos_ord, pagina, total_pags, inicio, fin
    )
    return texto, teclado


# --- BARRA INFERIOR: MIS MATERIAS ---
@router.message(F.text == BTN_MIS_MATERIAS)
async def cmd_mis_materias(
    message: Message, state: FSMContext, ctx: AppContext
) -> None:
    await state.clear()
    perfil = ctx.storage.obtener_perfil(message.from_user.id, reactivar=True)
    if not perfil.get("onboarded"):
        await message.answer("Primero configura tu Centro Universitario y Ciclo con /start.")
        return

    if not perfil["materias"]:
        await message.answer(
            "Aun no tienes materias en seguimiento. Toca <b>Agregar</b> en la barra de abajo."
        )
        return

    ctx.notificador.log_admin("Abrio Mis materias", message)
    await ctx.tg.send_message(
        chat_id=message.chat.id,
        text="<b>Mis materias</b>\nSelecciona una materia para ver su tabla y gestionar ⭐ favoritos o prioridades:",
        reply_markup=kb_lista_materias(
            perfil,
            ctx.monitor.nombres_materias,
            prefijo="mat:tbl",
            mostrar_acciones_eliminar=True,
        ),
    )


# --- BARRA INFERIOR: CONSULTAR OFERTA (CUALQUIER CLAVE) ---
@router.message(F.text == BTN_CONSULTAR)
@router.message(Command("consultar"))
async def cmd_consultar_oferta(
    message: Message, state: FSMContext, ctx: AppContext
) -> None:
    perfil = ctx.storage.obtener_perfil(message.from_user.id, reactivar=True)
    if not perfil.get("onboarded") or not perfil.get("cu") or not perfil.get("ciclo"):
        await message.answer("Primero configura tu Centro Universitario y Ciclo con /start.")
        return

    await state.set_state(MateriaStates.esperando_consulta)
    teclado = (
        kb_lista_materias(perfil, ctx.monitor.nombres_materias, prefijo="mat:tbl")
        if perfil["materias"]
        else None
    )
    texto = (
        "<b>Consultar oferta en SIIAU</b>\n"
        "Escribe la clave de cualquier materia (aunque no la estes siguiendo) "
        "para ver sus secciones y cupos:"
    )
    if perfil["materias"]:
        texto += "\n\n<i>O toca una de tus materias abajo:</i>"
    await ctx.tg.send_message(chat_id=message.chat.id, text=texto, reply_markup=teclado)


@router.message(MateriaStates.esperando_consulta)
async def procesar_clave_consulta(
    message: Message, state: FSMContext, ctx: AppContext
) -> None:
    if not message.text:
        await message.answer("Envia la clave de la materia como texto (ej. IL350).")
        return
    if message.text.startswith("/"):
        await state.clear()
        await message.answer("Consulta cancelada. Envia tu comando de nuevo.")
        return

    claves = parsear_claves(message.text)
    await state.clear()
    if not claves:
        await message.answer("No detecte ninguna clave valida.")
        return

    clave = claves[0]
    perfil = ctx.storage.obtener_perfil(message.from_user.id, reactivar=True)
    ciclo, cu = perfil.get("ciclo", ""), perfil.get("cu", "")
    chat_id = message.chat.id

    espera_id = await ctx.tg.send_message(
        chat_id, f"Consultando <b>{html.escape(clave)}</b> en SIIAU..."
    )
    cursos = await ctx.siiau_client.buscar_materia(ciclo, cu, clave)
    if espera_id:
        await ctx.tg.delete_message(chat_id, espera_id)

    if cursos is None:
        await ctx.tg.send_message(
            chat_id,
            f"No se pudo conectar con SIIAU al consultar <b>{html.escape(clave)}</b>.",
        )
        return
    if not cursos:
        await ctx.tg.send_message(
            chat_id,
            f"No se encontraron registros para <b>{html.escape(clave)}</b> en {html.escape(ctx.catalogo.nombre_ciclo(ciclo))}.",
        )
        return

    esta_seguida = clave in perfil["materias"]
    if esta_seguida:
        ctx.monitor.poblar_estado_inicial(ciclo, cu, clave, cursos)

    nota = "" if esta_seguida else "Vista previa: no estas siguiendo esta materia todavia."
    await _enviar_tabla_materia(
        ctx, chat_id, clave, cursos, esta_seguida=esta_seguida, nota=nota
    )
    ctx.notificador.log_admin(
        f"Consulto oferta de clave {clave} (seguida={esta_seguida})", message
    )


@router.callback_query(F.data.startswith("mat:add:"))
async def cb_agregar_desde_consulta(callback: CallbackQuery, ctx: AppContext) -> None:
    clave = callback.data.split(":", 2)[2]
    user_id = callback.from_user.id
    perfil = ctx.storage.obtener_perfil(user_id, reactivar=True)
    ciclo, cu = perfil.get("ciclo", ""), perfil.get("cu", "")

    if clave in perfil["materias"]:
        await callback.answer(f"Ya sigues {clave}.")
        await ctx.tg.edit_reply_markup(
            callback.message.chat.id,
            callback.message.message_id,
            kb_tabla_materia(clave, esta_seguida=True),
        )
        return

    await callback.answer(f"Agregando {clave}...")
    agregadas, resumen = await agregar_claves_en_lote(ctx, user_id, perfil, [clave])
    if agregadas:
        _, _, cursos = agregadas[0]
        nombre = cursos[0]["materia"]
        hora = datetime.now().strftime("%H:%M:%S")
        md = generar_tabla_oferta_md(
            nombre,
            clave,
            cursos,
            hora_actualizacion=hora,
            nota="Agregada a tus materias. Usa ⭐ Favoritos / Priorizar para ajustar alertas.",
        )
        bloques = generar_bloques_oferta_html(nombre, clave, cursos, hora_actualizacion=hora)
        await ctx.notificador.actualizar_tabla_o_reenviar(
            chat_id=callback.message.chat.id,
            message_id=callback.message.message_id,
            markdown_text=md,
            bloques_html=bloques,
            reply_markup=kb_tabla_materia(clave, esta_seguida=True),
        )
        ctx.notificador.log_admin(f"Agrego {clave} desde consulta rapida", callback)
    else:
        await ctx.tg.send_message(callback.message.chat.id, "\n".join(resumen))


@router.callback_query(F.data.startswith("mat:tbl:"))
async def cb_mostrar_tabla_materia(
    callback: CallbackQuery, state: FSMContext, ctx: AppContext
) -> None:
    await state.clear()
    clave = callback.data.split(":", 2)[2]
    perfil = ctx.storage.obtener_perfil(callback.from_user.id, reactivar=True)
    ciclo, cu = perfil.get("ciclo", ""), perfil.get("cu", "")
    await callback.answer(f"Consultando {clave}...")

    cursos = await ctx.siiau_client.buscar_materia(ciclo, cu, clave)
    if not cursos:
        await ctx.tg.send_message(
            callback.message.chat.id,
            f"No se pudo consultar SIIAU para <b>{html.escape(clave)}</b> en este momento.",
        )
        return

    esta_seguida = clave in perfil["materias"]
    if esta_seguida:
        ctx.monitor.poblar_estado_inicial(ciclo, cu, clave, cursos)
    await _enviar_tabla_materia(
        ctx, callback.message.chat.id, clave, cursos, esta_seguida=esta_seguida
    )
    ctx.notificador.log_admin(f"Consulto tabla de {clave}", callback)


@router.callback_query(F.data.startswith("mat:ref:"))
async def cb_refrescar_tabla_materia(callback: CallbackQuery, ctx: AppContext) -> None:
    clave = callback.data.split(":", 2)[2]
    perfil = ctx.storage.obtener_perfil(callback.from_user.id, reactivar=True)
    ciclo, cu = perfil.get("ciclo", ""), perfil.get("cu", "")
    await callback.answer(f"Actualizando {clave}...")

    cursos = await ctx.siiau_client.buscar_materia(ciclo, cu, clave)
    if not cursos:
        await callback.answer("SIIAU no respondio. Intenta de nuevo.", show_alert=True)
        return

    esta_seguida = clave in perfil["materias"]
    if esta_seguida:
        ctx.monitor.poblar_estado_inicial(ciclo, cu, clave, cursos)
    nombre = cursos[0]["materia"]
    hora = datetime.now().strftime("%H:%M:%S")
    md = generar_tabla_oferta_md(nombre, clave, cursos, hora_actualizacion=hora)
    bloques = generar_bloques_oferta_html(nombre, clave, cursos, hora_actualizacion=hora)

    await ctx.notificador.actualizar_tabla_o_reenviar(
        chat_id=callback.message.chat.id,
        message_id=callback.message.message_id,
        markdown_text=md,
        bloques_html=bloques,
        reply_markup=kb_tabla_materia(clave, esta_seguida=esta_seguida),
    )
    ctx.notificador.log_admin(f"Refresco tabla de {clave}", callback)


# --- GESTIONAR NRCS DE UNA MATERIA ---
@router.callback_query(F.data.startswith("mat:nrcs_new:"))
async def cb_gestionar_nrcs_nuevo(callback: CallbackQuery, ctx: AppContext) -> None:
    _, _, clave, pag_str = callback.data.split(":", 3)
    await callback.answer("Cargando secciones...")
    ctx.notificador.log_admin(f"Abrio Favoritos / Priorizar NRCs de {clave}", callback)
    texto, teclado = await _preparar_gestion_nrcs(
        ctx, callback.from_user.id, clave, int(pag_str)
    )
    await ctx.tg.send_message(callback.message.chat.id, texto, reply_markup=teclado)


@router.callback_query(F.data.startswith("mat:nrcs:"))
async def cb_gestionar_nrcs_editar(callback: CallbackQuery, ctx: AppContext) -> None:
    _, _, clave, pag_str = callback.data.split(":", 3)
    await callback.answer()
    texto, teclado = await _preparar_gestion_nrcs(
        ctx, callback.from_user.id, clave, int(pag_str)
    )
    await editar_o_enviar(
        ctx,
        callback.message.chat.id,
        callback.message.message_id,
        texto,
        reply_markup=teclado,
    )


@router.callback_query(F.data.startswith("mat:nrc:"))
async def cb_detalle_seccion(callback: CallbackQuery, ctx: AppContext) -> None:
    _, _, clave, nrc, pag_str = callback.data.split(":", 4)
    perfil = ctx.storage.obtener_perfil(callback.from_user.id, reactivar=True)
    ciclo, cu = perfil.get("ciclo", ""), perfil.get("cu", "")
    cursos_map = await ctx.monitor.asegurar_datos_materia(ciclo, cu, clave)
    curso = cursos_map.get(nrc)

    if not curso:
        await callback.answer("Esa seccion ya no aparece en memoria.", show_alert=True)
        texto, teclado = await _preparar_gestion_nrcs(
            ctx, callback.from_user.id, clave, int(pag_str)
        )
        await editar_o_enviar(
            ctx,
            callback.message.chat.id,
            callback.message.message_id,
            texto,
            reply_markup=teclado,
        )
        return

    await editar_o_enviar(
        ctx,
        callback.message.chat.id,
        callback.message.message_id,
        texto_detalle_seccion(perfil, clave, curso),
        reply_markup=kb_seccion_acciones(perfil, clave, nrc, int(pag_str)),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("mat:set:"))
async def cb_cambiar_estado_seccion(callback: CallbackQuery, ctx: AppContext) -> None:
    _, _, clave, nrc, modo, pag_str = callback.data.split(":", 5)
    user_id = callback.from_user.id
    perfil = ctx.storage.obtener_perfil(user_id, reactivar=True)
    ciclo, cu = perfil.get("ciclo", ""), perfil.get("cu", "")

    fav_map = perfil.setdefault("nrcs_favoritos", {})
    prio_map = perfil.setdefault("nrcs_prioridad", {})
    igns = perfil.setdefault("nrcs_ignorados", [])

    aviso = ""
    log_msg = ""
    if modo == "f":
        lista = fav_map.setdefault(clave, [])
        if nrc in lista:
            lista.remove(nrc)
            if not lista:
                fav_map.pop(clave, None)
            aviso = f"NRC {nrc} quitado de favoritos."
            log_msg = f"Quito favorito NRC {nrc} en {clave}"
        else:
            lista.append(nrc)
            if nrc in igns:
                igns.remove(nrc)
            aviso = f"⭐ NRC {nrc} marcado como favorito."
            log_msg = f"Marco favorito NRC {nrc} en {clave}"
    elif modo == "n":
        if clave in prio_map and nrc in prio_map[clave]:
            prio_map[clave].remove(nrc)
            if not prio_map[clave]:
                prio_map.pop(clave, None)
        if nrc in igns:
            igns.remove(nrc)
        aviso = f"NRC {nrc} en modo normal."
        log_msg = f"Puso NRC {nrc} ({clave}) en modo normal"
    elif modo == "p":
        lista = prio_map.setdefault(clave, [])
        if nrc not in lista:
            lista.append(nrc)
        if nrc in igns:
            igns.remove(nrc)
        aviso = f"NRC {nrc} priorizado solo en {clave}."
        log_msg = f"Priorizo solo NRC {nrc} en {clave}"
    elif modo == "i":
        if nrc in igns:
            igns.remove(nrc)
            aviso = f"NRC {nrc} reactivado."
            log_msg = f"Reactivo alertas del NRC {nrc} en {clave}"
        else:
            igns.append(nrc)
            if clave in prio_map and nrc in prio_map[clave]:
                prio_map[clave].remove(nrc)
                if not prio_map[clave]:
                    prio_map.pop(clave, None)
            if clave in fav_map and nrc in fav_map[clave]:
                fav_map[clave].remove(nrc)
                if not fav_map[clave]:
                    fav_map.pop(clave, None)
            aviso = f"NRC {nrc} silenciado."
            log_msg = f"Silencio NRC {nrc} en {clave}"

    ctx.storage.actualizar_perfil(user_id, perfil)
    ctx.notificador.log_admin(log_msg, callback)

    curso = ctx.monitor.estado_global.get((ciclo, cu, clave), {}).get(nrc)
    if curso:
        await editar_o_enviar(
            ctx,
            callback.message.chat.id,
            callback.message.message_id,
            texto_detalle_seccion(perfil, clave, curso),
            reply_markup=kb_seccion_acciones(perfil, clave, nrc, int(pag_str)),
        )
    await callback.answer(aviso)


# --- COMPARTIR Y ELIMINAR MATERIAS ---
@router.callback_query(F.data.startswith("mat:shr:"))
async def cb_compartir_materia(callback: CallbackQuery, ctx: AppContext) -> None:
    clave = callback.data.split(":", 2)[2]
    perfil = ctx.storage.obtener_perfil(callback.from_user.id, reactivar=True)
    cu = perfil.get("cu") or "D"
    ciclo = perfil.get("ciclo") or ctx.catalogo.ciclo_mas_reciente()
    nombre = ctx.monitor.nombres_materias.get((ciclo, cu, clave), clave)
    nom_cu = ctx.catalogo.nombre_centro(cu)
    nom_ciclo = ctx.catalogo.nombre_ciclo(ciclo)

    url, _, _ = construir_deeplink(ctx.bot_username, cu, ciclo, [clave])
    texto_share = f"Monitorea cupos de {nombre} ({clave}) en {nom_cu} ({nom_ciclo}):"

    ctx.notificador.log_admin(
        f"Compartio enlace de materia {clave} ({cu}/{ciclo})", callback
    )
    await ctx.tg.send_message(
        chat_id=callback.message.chat.id,
        text=(
            f"<b>Compartir {html.escape(nombre)} ({html.escape(clave)})</b>\n\n"
            f"Centro: {html.escape(nom_cu)} | Ciclo: {html.escape(nom_ciclo)}\n\n"
            f"<code>{html.escape(url)}</code>"
        ),
        reply_markup=kb_compartir(url, texto_share),
    )
    await callback.answer()


@router.callback_query(F.data == "mat:delmenu")
async def cb_menu_eliminar(callback: CallbackQuery, ctx: AppContext) -> None:
    perfil = ctx.storage.obtener_perfil(callback.from_user.id, reactivar=True)
    if not perfil["materias"]:
        await callback.answer("No tienes materias en seguimiento.", show_alert=True)
        return
    await ctx.tg.send_message(
        chat_id=callback.message.chat.id,
        text="Selecciona la materia que deseas eliminar (o usa <b>Eliminar todas</b>):",
        reply_markup=kb_lista_materias(
            perfil, ctx.monitor.nombres_materias, prefijo="mat:del"
        ),
    )
    await callback.answer()


@router.callback_query(F.data == "mat:delall")
async def cb_pedir_eliminar_todas(callback: CallbackQuery, ctx: AppContext) -> None:
    perfil = ctx.storage.obtener_perfil(callback.from_user.id, reactivar=True)
    cantidad = len(perfil["materias"])
    if cantidad == 0:
        await callback.answer("No tienes materias para eliminar.", show_alert=True)
        return
    await ctx.tg.send_message(
        chat_id=callback.message.chat.id,
        text=(
            f"Seguro que deseas eliminar las <b>{cantidad} materia(s)</b> "
            "de tu seguimiento (incluyendo sus favoritos y filtros)?"
        ),
        reply_markup=kb_confirmar_eliminar_todas(cantidad),
    )
    await callback.answer()


@router.callback_query(F.data == "mat:delallc")
async def cb_confirmar_eliminar_todas(callback: CallbackQuery, ctx: AppContext) -> None:
    user_id = callback.from_user.id
    perfil = ctx.storage.obtener_perfil(user_id, reactivar=True)
    cantidad = len(perfil["materias"])

    perfil["materias"] = []
    perfil["nrcs_favoritos"] = {}
    perfil["nrcs_prioridad"] = {}
    perfil["nrcs_ignorados"] = []
    ctx.fav_snapshots.pop(user_id, None)
    ctx.storage.actualizar_perfil(user_id, perfil)
    ctx.notificador.log_admin(f"Elimino todas sus materias ({cantidad})", callback)

    await editar_o_enviar(
        ctx,
        callback.message.chat.id,
        callback.message.message_id,
        f"Se eliminaron tus <b>{cantidad} materia(s)</b>. Tu lista esta vacia.",
    )
    await callback.answer("Todas las materias eliminadas.")


@router.callback_query(F.data == "mat:delcancel")
async def cb_cancelar_eliminar_todas(callback: CallbackQuery, ctx: AppContext) -> None:
    await editar_o_enviar(
        ctx,
        callback.message.chat.id,
        callback.message.message_id,
        "Eliminacion cancelada.",
    )
    await callback.answer()


@router.callback_query(F.data.startswith("mat:del:"))
async def cb_pedir_eliminar_materia(callback: CallbackQuery, ctx: AppContext) -> None:
    clave = callback.data.split(":", 2)[2]
    await ctx.tg.send_message(
        chat_id=callback.message.chat.id,
        text=f"Seguro que deseas dejar de monitorear <b>{html.escape(clave)}</b>?",
        reply_markup=kb_confirmar_eliminar(clave),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("mat:delc:"))
async def cb_confirmar_eliminar_materia(callback: CallbackQuery, ctx: AppContext) -> None:
    clave = callback.data.split(":", 2)[2]
    user_id = callback.from_user.id
    perfil = ctx.storage.obtener_perfil(user_id, reactivar=True)
    ciclo, cu = perfil.get("ciclo", ""), perfil.get("cu", "")
    nrcs = set(ctx.monitor.estado_global.get((ciclo, cu, clave), {}).keys())

    ctx.storage.limpiar_materia(perfil, clave, nrcs)
    ctx.storage.actualizar_perfil(user_id, perfil)
    ctx.notificador.log_admin(f"Elimino materia {clave}", callback)

    await editar_o_enviar(
        ctx,
        callback.message.chat.id,
        callback.message.message_id,
        f"Materia <b>{html.escape(clave)}</b> eliminada de tu seguimiento.",
    )
    await callback.answer(f"Materia {clave} eliminada.")


@router.message(Command("eliminar"))
async def cmd_eliminar(message: Message, ctx: AppContext) -> None:
    perfil = ctx.storage.obtener_perfil(message.from_user.id, reactivar=True)
    if not perfil["materias"]:
        await message.answer("No tienes materias en seguimiento para eliminar.")
        return
    await ctx.tg.send_message(
        chat_id=message.chat.id,
        text="Selecciona la materia que deseas eliminar (o usa <b>Eliminar todas</b>):",
        reply_markup=kb_lista_materias(
            perfil, ctx.monitor.nombres_materias, prefijo="mat:del"
        ),
    )


# --- AGREGAR MULTIPLES CLAVES ---
@router.message(F.text == BTN_AGREGAR)
@router.message(Command("agregar"))
async def cmd_agregar(message: Message, state: FSMContext, ctx: AppContext) -> None:
    perfil = ctx.storage.obtener_perfil(message.from_user.id, reactivar=True)
    if not perfil.get("onboarded") or not perfil.get("cu") or not perfil.get("ciclo"):
        await message.answer("Primero elige tu Centro Universitario y Ciclo con /start.")
        return
    es_admin = bool(ADMIN_CHAT_ID and str(message.from_user.id) == str(ADMIN_CHAT_ID))
    if not es_admin and len(perfil["materias"]) >= MAX_MATERIAS_POR_USUARIO:
        await message.answer(
            f"Alcanzaste el limite de <b>{MAX_MATERIAS_POR_USUARIO} materias</b>. Usa /eliminar primero."
        )
        return

    await state.set_state(MateriaStates.esperando_claves)
    await message.answer(
        "<b>Agregar materias</b>\n"
        "Escribe una o varias claves separadas por espacio o coma "
        "(ej. <code>IL350, I7022 CC200</code>):"
    )


@router.message(MateriaStates.esperando_claves)
async def procesar_claves(message: Message, state: FSMContext, ctx: AppContext) -> None:
    if not message.text:
        await message.answer("Envia las claves como texto (ej. IL350, I7022).")
        return
    if message.text.startswith("/"):
        await state.clear()
        await message.answer("Registro cancelado. Envia tu comando de nuevo.")
        return

    claves = parsear_claves(message.text)
    await state.clear()
    if not claves:
        await message.answer("No detecte ninguna clave valida.")
        return

    user_id = message.from_user.id
    chat_id = message.chat.id
    perfil = ctx.storage.obtener_perfil(user_id, reactivar=True)

    espera_id = await ctx.tg.send_message(
        chat_id, f"Consultando {len(claves)} clave(s) en SIIAU..."
    )
    agregadas, resumen_lineas = await agregar_claves_en_lote(ctx, user_id, perfil, claves)

    ctx.notificador.log_admin(
        f"Agrego claves [{', '.join(claves)}] -> {len(agregadas)} agregadas", message
    )
    if espera_id:
        await ctx.tg.delete_message(chat_id, espera_id)

    if len(agregadas) == 1 and len(claves) == 1:
        clave, _, cursos = agregadas[0]
        await _enviar_tabla_materia(
            ctx,
            chat_id,
            clave,
            cursos,
            esta_seguida=True,
            nota="Materia agregada. Usa ⭐ Favoritos / Priorizar para ajustar alertas.",
        )
    else:
        kb = (
            kb_lista_materias(perfil, ctx.monitor.nombres_materias, prefijo="mat:tbl")
            if agregadas
            else None
        )
        await ctx.tg.send_message(
            chat_id=chat_id,
            text=(
                "<b>Resultado de la busqueda:</b>\n\n"
                + "\n".join(resumen_lineas)
                + ("\n\nToca una materia para ver su tabla:" if agregadas else "")
            ),
            reply_markup=kb,
        )


# --- BOTONES RAPIDOS EN ALERTAS (CON FEEDBACK VISUAL EN VIVO) ---
@router.callback_query(F.data.startswith("al:"))
async def cb_acciones_alerta(callback: CallbackQuery, ctx: AppContext) -> None:
    partes = callback.data.split(":")
    accion = partes[1]
    user_id = callback.from_user.id
    perfil = ctx.storage.obtener_perfil(user_id, reactivar=True)
    ciclo, cu = perfil.get("ciclo", ""), perfil.get("cu", "")

    if accion == "ok":
        clave = partes[2]
        if clave in perfil["materias"]:
            nrcs = set(ctx.monitor.estado_global.get((ciclo, cu, clave), {}).keys())
            ctx.storage.limpiar_materia(perfil, clave, nrcs)
            ctx.storage.actualizar_perfil(user_id, perfil)
            ctx.notificador.log_admin(
                f"Dejo de seguir la materia {clave} (boton Ya me inscribi)", callback
            )
            await callback.answer(f"Dejaste de monitorear {clave}.", show_alert=True)
            await ctx.tg.edit_reply_markup(
                callback.message.chat.id, callback.message.message_id, None
            )
        else:
            await callback.answer(f"Ya habias dejado de seguir {clave}.")
        return

    clave, nrc = partes[2], partes[3]
    if clave not in perfil["materias"]:
        await callback.answer(f"Ya no sigues la materia {clave}.", show_alert=True)
        return

    fav_map = perfil.setdefault("nrcs_favoritos", {})
    prio_map = perfil.setdefault("nrcs_prioridad", {})
    igns = perfil.setdefault("nrcs_ignorados", [])

    if accion == "f":
        lista = fav_map.setdefault(clave, [])
        if nrc in lista:
            lista.remove(nrc)
            if not lista:
                fav_map.pop(clave, None)
            aviso = f"NRC {nrc} quitado de favoritos."
            log_msg = f"Quito ⭐ favorito del NRC {nrc} ({clave}) desde alerta"
        else:
            lista.append(nrc)
            if nrc in igns:
                igns.remove(nrc)
            aviso = f"⭐ NRC {nrc} marcado como favorito."
            log_msg = f"Marco ⭐ favorito el NRC {nrc} ({clave}) desde alerta"
    elif accion == "p":
        lista = prio_map.setdefault(clave, [])
        if nrc in lista:
            lista.remove(nrc)
            if not lista:
                prio_map.pop(clave, None)
            aviso = f"Restaurados todos los NRCs de {clave}."
            log_msg = f"Desactivo 'Solo este NRC' para {nrc} en {clave} (ahora sigue toda la materia)"
        else:
            lista.append(nrc)
            if nrc in igns:
                igns.remove(nrc)
            aviso = f"Ahora solo te avisara del NRC {nrc} en {clave}."
            log_msg = f"Activo 'Solo este NRC' para {nrc} en {clave} (otras materias siguen normal)"
    elif accion == "i":
        if nrc in igns:
            igns.remove(nrc)
            aviso = f"Alertas activadas de nuevo para el NRC {nrc}."
            log_msg = f"Reactivo alertas del NRC {nrc} ({clave}) desde alerta"
        else:
            igns.append(nrc)
            if clave in prio_map and nrc in prio_map[clave]:
                prio_map[clave].remove(nrc)
                if not prio_map[clave]:
                    prio_map.pop(clave, None)
            if clave in fav_map and nrc in fav_map[clave]:
                fav_map[clave].remove(nrc)
                if not fav_map[clave]:
                    fav_map.pop(clave, None)
            aviso = f"NRC {nrc} silenciado (el resto de {clave} sigue activo)."
            log_msg = f"Silencio el NRC {nrc} en {clave} desde alerta"
    else:
        await callback.answer("Accion no reconocida.")
        return

    ctx.storage.actualizar_perfil(user_id, perfil)
    ctx.notificador.log_admin(log_msg, callback)

    # Actualizar los botones de esa misma alerta para dar feedback visual inmediato
    es_fav = nrc in fav_map.get(clave, [])
    es_prio = nrc in prio_map.get(clave, [])
    es_sil = nrc in igns
    nuevo_kb = kb_alerta(clave, nrc, "LIBERADO", es_fav, es_prio, es_sil)
    await ctx.tg.edit_reply_markup(
        callback.message.chat.id, callback.message.message_id, nuevo_kb
    )
    await callback.answer(aviso)
