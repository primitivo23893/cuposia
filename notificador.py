import asyncio
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime
import html
import itertools
import logging
from typing import Any, Optional

from config import ADMIN_CHAT_ID, RETRASO_NOTIFICACION_USUARIOS
from filters import debe_notificar_usuario
from storage import Storage
from telegram_api import TelegramAPI
from ui.keyboards import kb_alerta
from ui.texts import texto_alerta

logger = logging.getLogger("siiau_bot.notificador")


@dataclass(order=True)
class _EnvioItem:
    prioridad: int
    seq: int
    chat_id: str = field(compare=False)
    text: str = field(compare=False)
    reply_markup: Optional[dict[str, Any]] = field(default=None, compare=False)
    disable_notification: bool = field(default=False, compare=False)
    message_effect_id: Optional[str] = field(default=None, compare=False)


class Notificador:
    """
    Cola con prioridad para garantizar envio inmediato de alertas:
    - Prioridad 0: Favoritos (⭐) y admin.
    - Prioridad 1: Alertas normales.
    - Prioridad 2: Logs en tiempo real al admin y broadcasts.
    """

    def __init__(self, tg_api: TelegramAPI, storage: Storage) -> None:
        self.tg = tg_api
        self.storage = storage
        self._cola: asyncio.PriorityQueue[_EnvioItem] = asyncio.PriorityQueue()
        self._seq = itertools.count()
        self._workers: list[asyncio.Task] = []
        self.errores_recientes: deque[str] = deque(maxlen=10)

    def registrar_error(self, texto: str) -> None:
        stamp = datetime.now().strftime("%H:%M:%S")
        self.errores_recientes.append(f"[{stamp}] {texto}")

    def iniciar(self, num_workers: int = 3) -> None:
        self._workers = [
            asyncio.create_task(self._worker(), name=f"tg_worker_{i}")
            for i in range(num_workers)
        ]

    async def detener(self) -> None:
        for w in self._workers:
            w.cancel()
        if self._workers:
            await asyncio.gather(*self._workers, return_exceptions=True)
        self._workers.clear()

    async def _worker(self) -> None:
        while True:
            item = await self._cola.get()
            try:
                await self.tg.send_message(
                    chat_id=item.chat_id,
                    text=item.text,
                    reply_markup=item.reply_markup,
                    disable_notification=item.disable_notification,
                    message_effect_id=item.message_effect_id,
                )
                if item.prioridad >= 2:
                    await asyncio.sleep(0.05)
            except asyncio.CancelledError:
                raise
            except Exception as e:
                logger.error("Error en worker de envio: %s", e)
                self.registrar_error(f"Worker envio: {e}")
            finally:
                self._cola.task_done()

    def encolar(
        self,
        prioridad: int,
        chat_id: int | str,
        text: str,
        reply_markup: Optional[dict[str, Any]] = None,
        disable_notification: bool = False,
        message_effect_id: Optional[str] = None,
    ) -> None:
        item = _EnvioItem(
            prioridad=prioridad,
            seq=next(self._seq),
            chat_id=str(chat_id),
            text=text,
            reply_markup=reply_markup,
            disable_notification=disable_notification,
            message_effect_id=message_effect_id,
        )
        self._cola.put_nowait(item)

    async def _encolar_con_retraso(
        self,
        retraso: float,
        prioridad: int,
        chat_id: int | str,
        text: str,
        reply_markup: Optional[dict[str, Any]] = None,
        disable_notification: bool = False,
        message_effect_id: Optional[str] = None,
    ) -> None:
        if retraso > 0:
            await asyncio.sleep(retraso)
        self.encolar(
            prioridad=prioridad,
            chat_id=chat_id,
            text=text,
            reply_markup=reply_markup,
            disable_notification=disable_notification,
            message_effect_id=message_effect_id,
        )

    async def enviar_texto_largo_html(
        self,
        chat_id: int | str,
        bloques: list[str],
        reply_markup_ultimo: Optional[dict[str, Any]] = None,
        separador: str = "\n\n",
        max_len: int = 3850,
    ) -> Optional[int]:
        mensajes: list[str] = []
        acumulado = ""
        for bloque in bloques:
            candidato = f"{acumulado}{separador}{bloque}" if acumulado else bloque
            if len(candidato) <= max_len:
                acumulado = candidato
            else:
                if acumulado:
                    mensajes.append(acumulado)
                if len(bloque) <= max_len:
                    acumulado = bloque
                else:
                    for i in range(0, len(bloque), max_len):
                        mensajes.append(bloque[i : i + max_len])
                    acumulado = ""
        if acumulado:
            mensajes.append(acumulado)

        ultimo_id: Optional[int] = None
        for idx, texto in enumerate(mensajes):
            kb = reply_markup_ultimo if idx == len(mensajes) - 1 else None
            ultimo_id = await self.tg.send_message(chat_id, texto, reply_markup=kb)
        return ultimo_id

    async def enviar_tabla_o_html(
        self,
        chat_id: int | str,
        markdown_text: str,
        bloques_html: list[str],
        reply_markup: Optional[dict[str, Any]] = None,
    ) -> Optional[int]:
        msg_id = await self.tg.send_rich_message(
            chat_id=chat_id,
            markdown_text=markdown_text,
            reply_markup=reply_markup,
        )
        if msg_id is not None:
            return msg_id
        return await self.enviar_texto_largo_html(
            chat_id, bloques_html, reply_markup_ultimo=reply_markup
        )

    async def actualizar_tabla_o_reenviar(
        self,
        chat_id: int | str,
        message_id: int,
        markdown_text: str,
        bloques_html: list[str],
        reply_markup: Optional[dict[str, Any]] = None,
    ) -> Optional[int]:
        """Intenta editar el rich message en su lugar; si falla, reenvia abajo y borra el viejo."""
        ok = await self.tg.edit_rich_message(
            chat_id=chat_id,
            message_id=message_id,
            markdown_text=markdown_text,
            reply_markup=reply_markup,
        )
        if ok:
            return message_id

        nuevo_id = await self.enviar_tabla_o_html(
            chat_id=chat_id,
            markdown_text=markdown_text,
            bloques_html=bloques_html,
            reply_markup=reply_markup,
        )
        if nuevo_id is not None and nuevo_id != message_id:
            await self.tg.delete_message(chat_id, message_id)
        return nuevo_id

    def log_admin(self, accion: str, tg_obj: Any = None) -> None:
        if not ADMIN_CHAT_ID:
            return
        if tg_obj is not None and getattr(tg_obj, "from_user", None) is not None:
            user = tg_obj.from_user
            full_name = html.escape(user.full_name)
            username = f" (@{html.escape(user.username)})" if user.username else ""
            texto = (
                "<b>[LOG ADMIN]</b>\n"
                f"<b>Usuario:</b> {full_name}{username}\n"
                f"<b>ID:</b> <code>{user.id}</code>\n"
                f"<b>Accion:</b> {html.escape(accion)}"
            )
        else:
            texto = f"<b>[SISTEMA]</b>\n{html.escape(accion)}"

        self.encolar(
            prioridad=2, chat_id=ADMIN_CHAT_ID, text=texto, disable_notification=True
        )

    def notificar_evento(
        self,
        ciclo: str,
        cu: str,
        clave: str,
        nrc: str,
        curso: dict[str, Any],
        tipo: str,
        detalle_extra: str = "",
        solo_favoritos: bool = False,
    ) -> None:
        usuarios = self.storage.cargar()
        for uid, perfil in list(usuarios.items()):
            if perfil.get("ciclo") != ciclo or perfil.get("cu") != cu:
                continue

            debe, es_fav = debe_notificar_usuario(
                perfil=perfil,
                clave=clave,
                nrc=nrc,
                tipo=tipo,
                solo_favoritos=solo_favoritos,
            )
            if not debe:
                continue

            mensaje, disable_notif, effect_id = texto_alerta(
                clave, nrc, curso, tipo, es_fav, detalle_extra
            )
            es_prio = nrc in perfil.get("nrcs_prioridad", {}).get(clave, [])
            es_sil = nrc in perfil.get("nrcs_ignorados", [])
            teclado = kb_alerta(clave, nrc, tipo, es_fav, es_prio, es_sil)
            es_admin = bool(ADMIN_CHAT_ID and str(uid) == str(ADMIN_CHAT_ID))
            prioridad = 0 if (es_fav or es_admin) else 1

            if es_admin or RETRASO_NOTIFICACION_USUARIOS <= 0:
                self.encolar(
                    prioridad=prioridad,
                    chat_id=uid,
                    text=mensaje,
                    reply_markup=teclado,
                    disable_notification=disable_notif,
                    message_effect_id=effect_id,
                )
            else:
                asyncio.create_task(
                    self._encolar_con_retraso(
                        retraso=RETRASO_NOTIFICACION_USUARIOS,
                        prioridad=prioridad,
                        chat_id=uid,
                        text=mensaje,
                        reply_markup=teclado,
                        disable_notification=disable_notif,
                        message_effect_id=effect_id,
                    )
                )
