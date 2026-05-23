"""Telegram bot notifier for financial alerts."""

from __future__ import annotations

import logging
import os

from dotenv import load_dotenv
from telegram import Bot
from telegram.constants import ParseMode

from src.alerts.rules import Alert

load_dotenv()

logger = logging.getLogger(__name__)

_SEVERITY_EMOJI = {"red": "🔴", "yellow": "🟡", "green": "🟢"}


class TelegramNotifier:
    """Send alert messages via a Telegram bot."""

    def __init__(
        self,
        bot_token: str | None = None,
        chat_id: str | None = None,
    ) -> None:
        token = bot_token or os.environ.get("TELEGRAM_BOT_TOKEN", "")
        chat = chat_id or os.environ.get("TELEGRAM_CHAT_ID", "")
        if not token or not chat:
            raise EnvironmentError(
                "TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID must be set in .env"
            )
        self._bot = Bot(token=token)
        self._chat_id = chat

    async def send_alert(self, alert: Alert) -> None:
        """Send a single alert message."""
        emoji = _SEVERITY_EMOJI.get(alert.severity, "⚪")
        text = f"{emoji} *{alert.rule.replace('_', ' ').title()}*\n{alert.message}"
        await self._bot.send_message(
            chat_id=self._chat_id,
            text=text,
            parse_mode=ParseMode.MARKDOWN,
        )

    async def send_daily_summary(self, alerts: list[Alert]) -> None:
        """Send a grouped summary of all alerts."""
        if not alerts:
            await self._bot.send_message(
                chat_id=self._chat_id,
                text="✅ *Daily Finance Check* — All clear, no alerts!",
                parse_mode=ParseMode.MARKDOWN,
            )
            return

        lines = ["📊 *Daily Finance Summary*\n"]
        for alert in alerts:
            emoji = _SEVERITY_EMOJI.get(alert.severity, "⚪")
            lines.append(f"{emoji} {alert.message}")

        await self._bot.send_message(
            chat_id=self._chat_id,
            text="\n".join(lines),
            parse_mode=ParseMode.MARKDOWN,
        )
