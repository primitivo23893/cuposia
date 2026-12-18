from dataclasses import dataclass, field
from typing import Any, Optional

from monitor import MonitorOferta
from notificador import Notificador
from siiau.catalog import CatalogoSIIAU
from siiau.client import SiiauClient
from storage import Storage
from telegram_api import TelegramAPI
from ui.keyboards import kb_panel_principal
from ui.texts import texto_panel_principal


@dataclass
class AppContext:
    storage: Storage
    siiau_client: SiiauClient
    catalogo: CatalogoSIIAU
    tg: TelegramAPI
    notificador: Notificador
    monitor: MonitorOferta
    bot_username: str

    # Estado efimero en RAM para mejor UX
    ultimo_panel_msg: dict[int, int] = field(default_factory=dict)
    pending_deeplinks: dict[int, dict[str, Any]] = field(default_factory=dict)
    fav_snapshots: dict[int, dict[str, int]] = field(default_factory=dict)
    fav_ultima_hora: dict[int, str] = field(default_factory=dict)


async def enviar_panel_anclado(
    ctx: AppContext, chat_id: int, user_id: int, nota_extra: str = ""
) -> None:
    """Borra el panel viejo del usuario (si existe) y envia el nuevo abajo del chat."""
    anterior = ctx.ultimo_panel_msg.get(user_id)
    if anterior:
        await ctx.tg.delete_message(chat_id, anterior)

    perfil = ctx.storage.obtener_perfil(user_id, reactivar=True)
    texto = texto_panel_principal(
        perfil, ctx.catalogo, ctx.monitor.estado_global, ctx.monitor.nombres_materias
    )
    if nota_extra:
        texto = f"{texto}\n\n{nota_extra}"

    nuevo_id = await ctx.tg.send_message(
        chat_id=chat_id,
        text=texto,
        reply_markup=kb_panel_principal(perfil, ctx.catalogo),
    )
    if nuevo_id:
        ctx.ultimo_panel_msg[user_id] = nuevo_id


async def editar_o_enviar(
    ctx: AppContext,
    chat_id: int,
    message_id: int,
    texto: str,
    reply_markup: Optional[dict[str, Any]] = None,
) -> Optional[int]:
    ok = await ctx.tg.edit_message(
        chat_id=chat_id,
        message_id=message_id,
        text=texto,
        reply_markup=reply_markup,
    )
    if ok:
        return message_id
    return await ctx.tg.send_message(
        chat_id=chat_id, text=texto, reply_markup=reply_markup
    )
