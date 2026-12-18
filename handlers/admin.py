import asyncio
import html

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from config import ADMIN_CHAT_ID
from handlers.common import AppContext, editar_o_enviar
from handlers.states import AdminStates
from ui.keyboards import kb_admin, kb_broadcast_confirmar
from ui.texts import texto_admin

router = Router(name="admin")


def _es_admin(user_id: int) -> bool:
    return bool(ADMIN_CHAT_ID and str(user_id) == str(ADMIN_CHAT_ID))


@router.message(Command("admin"))
async def cmd_admin(message: Message, ctx: AppContext) -> None:
    if not _es_admin(message.from_user.id):
        return
    texto = texto_admin(
        ctx.storage.cargar(),
        ctx.monitor.stats,
        ctx.monitor.nombres_materias,
        list(ctx.notificador.errores_recientes),
        ctx.catalogo,
    )
    await ctx.tg.send_message(
        chat_id=message.chat.id,
        text=texto,
        reply_markup=kb_admin(ctx.monitor.stats["pausado_global"]),
    )


@router.callback_query(F.data == "adm:ref")
async def cb_admin_refrescar(callback: CallbackQuery, ctx: AppContext) -> None:
    if not _es_admin(callback.from_user.id):
        await callback.answer()
        return
    texto = texto_admin(
        ctx.storage.cargar(),
        ctx.monitor.stats,
        ctx.monitor.nombres_materias,
        list(ctx.notificador.errores_recientes),
        ctx.catalogo,
    )
    await editar_o_enviar(
        ctx,
        callback.message.chat.id,
        callback.message.message_id,
        texto,
        reply_markup=kb_admin(ctx.monitor.stats["pausado_global"]),
    )
    await callback.answer("Panel actualizado.")


@router.callback_query(F.data == "adm:tog")
async def cb_admin_toggle_monitor(callback: CallbackQuery, ctx: AppContext) -> None:
    if not _es_admin(callback.from_user.id):
        await callback.answer()
        return
    pausado = not ctx.monitor.stats["pausado_global"]
    ctx.monitor.stats["pausado_global"] = pausado

    texto = texto_admin(
        ctx.storage.cargar(),
        ctx.monitor.stats,
        ctx.monitor.nombres_materias,
        list(ctx.notificador.errores_recientes),
        ctx.catalogo,
    )
    await editar_o_enviar(
        ctx,
        callback.message.chat.id,
        callback.message.message_id,
        texto,
        reply_markup=kb_admin(pausado),
    )
    await callback.answer(
        "Monitoreo global pausado." if pausado else "Monitoreo global reanudado."
    )


@router.callback_query(F.data == "adm:cat")
async def cb_admin_refrescar_catalogo(callback: CallbackQuery, ctx: AppContext) -> None:
    if not _es_admin(callback.from_user.id):
        await callback.answer()
        return
    await callback.answer("Actualizando catalogo desde SIIAU...")
    if ctx.siiau_client.client is not None:
        ok = await ctx.catalogo.cargar(ctx.siiau_client.client)
        if not ok:
            ctx.notificador.registrar_error("No se pudo refrescar el catalogo SIIAU")
    texto = texto_admin(
        ctx.storage.cargar(),
        ctx.monitor.stats,
        ctx.monitor.nombres_materias,
        list(ctx.notificador.errores_recientes),
        ctx.catalogo,
    )
    await editar_o_enviar(
        ctx,
        callback.message.chat.id,
        callback.message.message_id,
        texto,
        reply_markup=kb_admin(ctx.monitor.stats["pausado_global"]),
    )


# --- BROADCAST CON VISTA PREVIA Y CONFIRMACION ---
@router.message(Command("broadcast"))
async def cmd_broadcast(
    message: Message, state: FSMContext, ctx: AppContext
) -> None:
    if not _es_admin(message.from_user.id):
        return
    await state.set_state(AdminStates.esperando_broadcast)
    await message.answer(
        "<b>Broadcast</b>\n\n"
        "Escribe el mensaje que deseas enviar a todos los usuarios activos "
        "(o envia /cancelar para abortar):"
    )


@router.message(AdminStates.esperando_broadcast)
async def msg_broadcast_preview(
    message: Message, state: FSMContext, ctx: AppContext
) -> None:
    if not _es_admin(message.from_user.id):
        await state.clear()
        return
    if not message.text or message.text.strip().lower() == "/cancelar":
        await state.clear()
        await message.answer("Broadcast cancelado.")
        return

    texto_libre = message.text
    await state.update_data(broadcast_texto=texto_libre)

    usuarios = ctx.storage.cargar()
    activos = [uid for uid, p in usuarios.items() if p.get("activo", True)]

    await ctx.tg.send_message(
        chat_id=message.chat.id,
        text=(
            f"<b>Vista previa ({len(activos)} usuario(s) activo(s)):</b>\n\n"
            f"{html.escape(texto_libre)}"
        ),
        reply_markup=kb_broadcast_confirmar(),
    )


@router.callback_query(F.data == "adm:bc_no")
async def cb_broadcast_cancelar(
    callback: CallbackQuery, state: FSMContext, ctx: AppContext
) -> None:
    if not _es_admin(callback.from_user.id):
        await callback.answer()
        return
    await state.clear()
    await editar_o_enviar(
        ctx, callback.message.chat.id, callback.message.message_id, "Broadcast cancelado."
    )
    await callback.answer()


@router.callback_query(F.data == "adm:bc_ok")
async def cb_broadcast_enviar(
    callback: CallbackQuery, state: FSMContext, ctx: AppContext
) -> None:
    if not _es_admin(callback.from_user.id):
        await callback.answer()
        return
    data = await state.get_data()
    await state.clear()
    texto_libre = data.get("broadcast_texto")
    if not texto_libre:
        await editar_o_enviar(
            ctx,
            callback.message.chat.id,
            callback.message.message_id,
            "No hay ningun borrador de broadcast activo.",
        )
        await callback.answer()
        return

    usuarios = ctx.storage.cargar()
    activos = [uid for uid, p in usuarios.items() if p.get("activo", True)]
    if not activos:
        await editar_o_enviar(
            ctx,
            callback.message.chat.id,
            callback.message.message_id,
            "No hay usuarios activos registrados.",
        )
        await callback.answer()
        return

    await callback.answer("Iniciando envio...")
    await editar_o_enviar(
        ctx,
        callback.message.chat.id,
        callback.message.message_id,
        f"Enviando mensaje a {len(activos)} usuario(s) activo(s)...",
    )

    cuerpo_html = html.escape(texto_libre)
    exitos = 0
    fallos = 0
    for uid in activos:
        msg_id = await ctx.tg.send_message(uid, cuerpo_html)
        if msg_id is not None:
            exitos += 1
        else:
            fallos += 1
        await asyncio.sleep(0.06)

    await editar_o_enviar(
        ctx,
        callback.message.chat.id,
        callback.message.message_id,
        "<b>Broadcast completado</b>\n\n"
        f"Enviados con exito: {exitos}\n"
        f"Fallos (bloquearon bot o error): {fallos}",
    )
