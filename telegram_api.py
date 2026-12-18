import asyncio
import copy
import logging
from typing import Any, Callable, Optional

logger = logging.getLogger("siiau_bot.telegram_api")


def _strip_styles(reply_markup: Optional[dict[str, Any]]) -> Optional[dict[str, Any]]:
    if not reply_markup or "inline_keyboard" not in reply_markup:
        return reply_markup
    copia = copy.deepcopy(reply_markup)
    for row in copia.get("inline_keyboard", []):
        for button in row:
            button.pop("style", None)
    return copia


class TelegramAPI:
    """
    Cliente ligero sobre la Bot API de Telegram via httpx.
    Permite enviar botones con color real (`style`: primary/success/danger),
    `copy_text`, `sendRichMessage` y edicion de tablas sin depender de la version de aiogram.
    """

    def __init__(
        self,
        token: str,
        http_client: Any,
        on_forbidden: Optional[Callable[[int | str], None]] = None,
        on_error: Optional[Callable[[str], None]] = None,
    ) -> None:
        self.base_url = f"https://api.telegram.org/bot{token}"
        self.http_client = http_client
        self._sem = asyncio.Semaphore(18)
        self._on_forbidden = on_forbidden
        self._on_error = on_error

    async def _post(
        self,
        method: str,
        payload: dict[str, Any],
        intentos: int = 3,
    ) -> tuple[bool, dict[str, Any]]:
        url = f"{self.base_url}/{method}"
        data = copy.deepcopy(payload)

        for intento in range(1, intentos + 1):
            try:
                async with self._sem:
                    resp = await self.http_client.post(url, json=data, timeout=15)

                try:
                    body = resp.json()
                except Exception:
                    body = {"ok": False, "description": resp.text}

                if resp.status_code == 200 and body.get("ok"):
                    return True, body

                desc = str(body.get("description", ""))
                desc_low = desc.lower()

                if resp.status_code == 429:
                    retry_after = float(
                        body.get("parameters", {}).get("retry_after", 1.0)
                    )
                    logger.warning(
                        "Rate limit (429) en %s. Esperando %.1fs.",
                        method,
                        retry_after + 0.5,
                    )
                    await asyncio.sleep(retry_after + 0.5)
                    continue

                if resp.status_code == 403:
                    chat_id = data.get("chat_id")
                    if chat_id is not None and self._on_forbidden:
                        self._on_forbidden(chat_id)
                    return False, body

                if resp.status_code == 400:
                    if "message is not modified" in desc_low:
                        return True, body
                    if "effect" in desc_low and "message_effect_id" in data:
                        data.pop("message_effect_id", None)
                        continue
                    if "style" in desc_low and "reply_markup" in data:
                        data["reply_markup"] = _strip_styles(data["reply_markup"])
                        continue
                    return False, body

                if intento < intentos:
                    await asyncio.sleep(0.8)
                else:
                    return False, body
            except Exception as e:
                logger.warning("Excepcion en %s (intento %d): %s", method, intento, e)
                if intento < intentos:
                    await asyncio.sleep(0.8)
                else:
                    if self._on_error:
                        self._on_error(f"{method}: {e}")
                    return False, {"ok": False, "description": str(e)}
        return False, {"ok": False, "description": "Max intentos agotados"}

    async def send_message(
        self,
        chat_id: int | str,
        text: str,
        reply_markup: Optional[dict[str, Any]] = None,
        disable_notification: bool = False,
        message_effect_id: Optional[str] = None,
    ) -> Optional[int]:
        payload: dict[str, Any] = {
            "chat_id": chat_id,
            "text": text,
            "parse_mode": "HTML",
            "disable_notification": disable_notification,
        }
        if reply_markup is not None:
            payload["reply_markup"] = reply_markup
        if message_effect_id:
            payload["message_effect_id"] = message_effect_id

        ok, body = await self._post("sendMessage", payload)
        if ok:
            return body.get("result", {}).get("message_id")
        desc = body.get("description", "")
        if desc and "forbidden" not in desc.lower():
            logger.error("sendMessage fallo (%s): %s", chat_id, desc)
            if self._on_error:
                self._on_error(f"sendMessage ({chat_id}): {desc}")
        return None

    async def edit_message(
        self,
        chat_id: int | str,
        message_id: int,
        text: str,
        reply_markup: Optional[dict[str, Any]] = None,
    ) -> bool:
        payload: dict[str, Any] = {
            "chat_id": chat_id,
            "message_id": message_id,
            "text": text,
            "parse_mode": "HTML",
        }
        if reply_markup is not None:
            payload["reply_markup"] = reply_markup
        ok, _ = await self._post("editMessageText", payload, intentos=2)
        return ok

    async def edit_reply_markup(
        self,
        chat_id: int | str,
        message_id: int,
        reply_markup: Optional[dict[str, Any]] = None,
    ) -> bool:
        payload: dict[str, Any] = {
            "chat_id": chat_id,
            "message_id": message_id,
            "reply_markup": reply_markup or {"inline_keyboard": []},
        }
        ok, _ = await self._post("editMessageReplyMarkup", payload, intentos=2)
        return ok

    async def delete_message(self, chat_id: int | str, message_id: int) -> bool:
        ok, _ = await self._post(
            "deleteMessage",
            {"chat_id": chat_id, "message_id": message_id},
            intentos=1,
        )
        return ok

    async def send_rich_message(
        self,
        chat_id: int | str,
        markdown_text: str,
        reply_markup: Optional[dict[str, Any]] = None,
        disable_notification: bool = False,
    ) -> Optional[int]:
        payload: dict[str, Any] = {
            "chat_id": chat_id,
            "rich_message": {"markdown": markdown_text},
            "disable_notification": disable_notification,
        }
        if reply_markup is not None:
            payload["reply_markup"] = reply_markup

        ok, body = await self._post("sendRichMessage", payload, intentos=2)
        if ok:
            return body.get("result", {}).get("message_id")
        logger.warning(
            "sendRichMessage fallo para %s: %s", chat_id, body.get("description")
        )
        return None

    async def edit_rich_message(
        self,
        chat_id: int | str,
        message_id: int,
        markdown_text: str,
        reply_markup: Optional[dict[str, Any]] = None,
    ) -> bool:
        payload: dict[str, Any] = {
            "chat_id": chat_id,
            "message_id": message_id,
            "rich_message": {"markdown": markdown_text},
        }
        if reply_markup is not None:
            payload["reply_markup"] = reply_markup

        ok, body = await self._post("editMessageText", payload, intentos=2)
        if not ok:
            logger.info(
                "editMessageText con rich_message fallo (%s): %s",
                chat_id,
                body.get("description"),
            )
        return ok
