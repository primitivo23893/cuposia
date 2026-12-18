# Monitor de Cupos SIIAU (Telegram Bot)

Bot local modular para monitorear cupos de SIIAU en tiempo real durante la agenda.

## Instalacion rapida

```bash
python -m venv venv
source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# Edita .env con tu TELEGRAM_BOT_TOKEN y ADMIN_CHAT_ID
```

## Pruebas automaticas

```bash
python -m unittest discover -s tests -v
```

## Ejecucion

```bash
python main.py
```
