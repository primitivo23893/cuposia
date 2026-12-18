from aiogram.fsm.state import State, StatesGroup


class OnboardingStates(StatesGroup):
    seleccionando_centro = State()
    esperando_primera_clave = State()


class ConfigStates(StatesGroup):
    buscando_centro = State()


class MateriaStates(StatesGroup):
    esperando_claves = State()
    esperando_consulta = State()


class FiltroLegacyStates(StatesGroup):
    esperando_nrc_prio = State()
    esperando_nrc_ign = State()


class AdminStates(StatesGroup):
    esperando_broadcast = State()
