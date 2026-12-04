import logging
import os
from html import escape

import requests

logger = logging.getLogger(__name__)


def send_telegram(message: str) -> bool:
    token, chat_id = os.getenv("TELEGRAM_TOKEN"), os.getenv("TELEGRAM_CHAT_ID")
    if not token or not chat_id:
        logger.info("Telegram notification skipped: credentials are not configured")
        return False
    try:
        response = requests.post(
            f"https://api.telegram.org/bot{token}/sendMessage",
            json={"chat_id": chat_id, "text": escape(message), "parse_mode": "HTML"},
            timeout=10,
        )
        response.raise_for_status()
        return bool(response.json().get("ok"))
    except (requests.RequestException, ValueError) as exc:
        logger.warning("Telegram notification failed (%s)", type(exc).__name__)
        return False
