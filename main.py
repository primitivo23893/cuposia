import asyncio
import logging

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.types import BotCommand, BotCommandScopeChat, BotCommandScopeDefault

from config import ADMIN_CHAT_ID, TELEGRAM_BOT_TOKEN, configurar_logging
from handlers import registrar_handlers
from handlers.common import AppContext
from monitor import MonitorOferta
from notificador import Notificador
from siiau.catalog import CatalogoSIIAU
from siiau.client import SiiauClient
from storage import Storage
from telegram_api import TelegramAPI


async def registrar_comandos_telegram(bot: Bot) -> None:
    comandos_usuarios = [
        BotCommand(command="start", description="Abre el panel y barra inferior"),
        BotCommand(command="agregar", description="Agrega una o varias claves"),
        BotCommand(command="consultar", description="Consulta la tabla de oferta actual"),
        BotCommand(command="favoritos", description="Tabla actualizable de ⭐ favoritos"),
        BotCommand(command="estado", description="Muestra materias, cupos y filtros"),
        BotCommand(command="pausa", description="Pausa temporalmente las alertas"),
        BotCommand(command="reanudar", description="Reanuda las alertas pausadas"),
        BotCommand(command="eliminar", description="Quita una materia del seguimiento"),
        BotCommand(command="help", description="Ayuda y atajos"),
    ]
    await bot.set_my_commands(comandos_usuarios, scope=BotCommandScopeDefault())

    if ADMIN_CHAT_ID:
        comandos_admin = comandos_usuarios + [
            BotCommand(command="admin", description="Panel de administracion"),
            BotCommand(command="broadcast", description="Enviar aviso a todos"),
        ]
        try:
            await bot.set_my_commands(
                comandos_admin, scope=BotCommandScopeChat(chat_id=int(ADMIN_CHAT_ID))
            )
        except Exception as e:
            logging.getLogger("siiau_bot").warning(
                "No se pudieron registrar comandos de admin: %s", e
            )


async def main() -> None:
    configurar_logging()
    logger = logging.getLogger("siiau_bot")

    if not TELEGRAM_BOT_TOKEN:
        raise RuntimeError(
            "Falta TELEGRAM_BOT_TOKEN. Definelo en .env o como variable de entorno."
        )

    bot = Bot(
        token=TELEGRAM_BOT_TOKEN,
        default=DefaultBotProperties(parse_mode="HTML"),
    )
    dp = Dispatcher()
    registrar_handlers(dp)

    storage = Storage()
    storage.cargar()

    siiau_client = SiiauClient()
    await siiau_client.iniciar()
    assert siiau_client.client is not None

    catalogo = CatalogoSIIAU()
    await catalogo.cargar(siiau_client.client)

    tg_api = TelegramAPI(
        token=TELEGRAM_BOT_TOKEN,
        http_client=siiau_client.client,
        on_forbidden=storage.desactivar_usuario,
    )
    notificador = Notificador(tg_api=tg_api, storage=storage)
    tg_api._on_error = notificador.registrar_error
    notificador.iniciar(num_workers=3)

    monitor = MonitorOferta(
        storage=storage, siiau_client=siiau_client, notificador=notificador
    )

    me = await bot.get_me()
    await registrar_comandos_telegram(bot)

    ctx = AppContext(
        storage=storage,
        siiau_client=siiau_client,
        catalogo=catalogo,
        tg=tg_api,
        notificador=notificador,
        monitor=monitor,
        bot_username=me.username or "",
    )

    logger.info("Bot @%s listo. Iniciando monitor y polling...", ctx.bot_username)
    monitor_task = asyncio.create_task(monitor.ejecutar(), name="monitor_oferta")

    try:
        await dp.start_polling(bot, ctx=ctx)
    finally:
        monitor_task.cancel()
        try:
            await monitor_task
        except asyncio.CancelledError:
            pass
        await notificador.detener()
        await siiau_client.cerrar()
        await bot.session.close()
        logger.info("Bot detenido limpiamente.")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
