from aiogram import Dispatcher

from handlers import admin, favoritos, materias, menu, onboarding


def registrar_handlers(dp: Dispatcher) -> None:
    dp.include_router(admin.router)
    dp.include_router(onboarding.router)
    dp.include_router(menu.router)
    dp.include_router(materias.router)
    dp.include_router(favoritos.router)
