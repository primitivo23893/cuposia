import logging
import os


def cargar_env(ruta: str = ".env") -> None:
    """Carga variables desde .env sin requerir librerias externas."""
    try:
        from dotenv import load_dotenv  # type: ignore

        load_dotenv(ruta)
        return
    except ImportError:
        pass

    if not os.path.exists(ruta):
        return
    with open(ruta, "r", encoding="utf-8") as f:
        for linea in f:
            linea = linea.strip()
            if not linea or linea.startswith("#") or "=" not in linea:
                continue
            clave, valor = linea.split("=", 1)
            clave = clave.strip()
            valor = valor.strip().strip('"').strip("'")
            os.environ.setdefault(clave, valor)


cargar_env()

TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
ADMIN_CHAT_ID = os.getenv("ADMIN_CHAT_ID", "").strip()

BASE_URL = "http://consulta.siiau.udg.mx/wco/"
FORMA_CONSULTA_URL = f"{BASE_URL}sspseca.forma_consulta"
CONSULTA_OFERTA_URL = f"{BASE_URL}sspseca.consulta_oferta"

#ARCHIVO_USUARIOS = "usuarios_siiau.json"
ARCHIVO_USUARIOS = os.getenv("ARCHIVO_USUARIOS", "usuarios_siiau.json").strip()
ARCHIVO_ALIAS_CENTROS = "alias_centros.json"
TIEMPO_ESPERA = 15
RETRASO_NOTIFICACION_USUARIOS = 0  # Segundos de retraso para usuarios normales

MAX_MATERIAS_POR_USUARIO = 8
MAX_CONCURRENCIA_SIIAU = 5
UMBRAL_FALLOS_SIIAU = 3
AUSENCIAS_PARA_CANCELACION = 2
UMBRAL_CAIDA_BRUSCA = 10  # Si baja de >=10 a 0 en un ciclo, exige 2 lecturas seguidas
UMBRALES_POCOS_LUGARES = (10, 5, 3, 2, 1)

MAX_CICLOS_MOSTRAR = 4
CENTROS_POR_PAGINA = 8
SECCIONES_POR_PAGINA = 8

# Efecto animado de confeti en Telegram Bot API (solo chats privados)
EFFECT_CONFETI = "5046509860389126442"


def configurar_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
