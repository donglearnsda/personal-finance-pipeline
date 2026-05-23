"""Parser for Timo Digital Bank plain-text notification emails."""

from __future__ import annotations

import logging
import os
import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Optional

from dotenv import load_dotenv

from .base_parser import BaseParser, RawTransaction

load_dotenv()

logger = logging.getLogger(__name__)

_TIMO_SENDER = os.getenv("TIMO_EMAIL_SENDER", "no-reply@timo.vn")
_VCB_ACCOUNT = os.getenv("VCB_ACCOUNT_NUMBER", "0491000171052")

# "vừa tăng 3.293.000 VND vào 18/05/2026 22:40"
# "vừa giảm 500.000 VND vào 18/05/2026 09:15"
_AMOUNT_PATTERN = re.compile(
    r"vừa\s+(tăng|giảm)\s+([\d\.]+)\s+VND\s+vào\s+(\d{2}/\d{2}/\d{4}\s+\d{2}:\d{2})",
    re.UNICODE,
)

# "Mô tả: ..."  (may span to end of sentence or line)
_DESC_PATTERN = re.compile(r"Mô tả:\s*(.+?)(?:\n|$)", re.DOTALL | re.UNICODE)

# Internal transfer: source account appears in description
_INTERNAL_PATTERN = re.compile(
    r"CT\s+tu\s+(\d+)",
    re.UNICODE,
)


def _parse_amount_str(raw: str) -> Decimal:
    """Parse '3.293.000' → Decimal(3293000)."""
    cleaned = raw.replace(".", "").replace(",", "")
    return Decimal(cleaned)


def _parse_date(date_str: str) -> Optional[date]:
    """Parse 'DD/MM/YYYY HH:MM' → date."""
    try:
        return datetime.strptime(date_str.strip(), "%d/%m/%Y %H:%M").date()
    except ValueError:
        return None


class TimoParser(BaseParser):
    """Parses Timo Spend Account notification emails.

    Timo is used for all non-Variable-Cost spending (Fixed Cost, Gift,
    Traveling, Sport Race, Buffer, Emergency Fund, Saving).

    Incoming transfers from the user's own VCB account are flagged as
    internal and excluded from analysis.
    """

    def can_parse(self, subject: str, sender: str) -> bool:
        return _TIMO_SENDER.lower() in sender.lower() or "timo" in sender.lower()

    def parse(
        self,
        email_id: str,
        body: str,
        html_body: str | None = None,
    ) -> RawTransaction | None:
        # Timo emails are plain-text; fall back to stripping HTML tags if needed
        text = body
        if not text and html_body:
            from bs4 import BeautifulSoup
            text = BeautifulSoup(html_body, "lxml").get_text(separator="\n", strip=True)

        if not text:
            logger.warning("Timo email %s has no content", email_id)
            return None

        # ── Parse amount, direction, date ─────────────────────────────────────
        amount_match = _AMOUNT_PATTERN.search(text)
        if not amount_match:
            logger.warning("Timo email %s: no amount pattern found — skipping", email_id)
            return None

        direction, amount_raw, date_raw = amount_match.groups()
        txn_date = _parse_date(date_raw)
        if txn_date is None:
            logger.warning("Timo email %s: could not parse date %r — skipping", email_id, date_raw)
            return None

        try:
            amount_abs = _parse_amount_str(amount_raw)
        except InvalidOperation:
            logger.warning("Timo email %s: invalid amount %r — skipping", email_id, amount_raw)
            return None

        # tăng = credit (positive), giảm = debit (negative / spending)
        signed_amount = amount_abs if direction == "tăng" else -amount_abs

        # ── Description ───────────────────────────────────────────────────────
        desc_match = _DESC_PATTERN.search(text)
        description = desc_match.group(1).strip() if desc_match else text[:200]

        # ── Internal transfer detection ───────────────────────────────────────
        # Credit from own VCB account = salary-funded top-up, skip analysis
        is_internal = False
        if direction == "tăng":
            internal_match = _INTERNAL_PATTERN.search(description)
            if internal_match:
                source_account = internal_match.group(1).strip()
                is_internal = source_account == _VCB_ACCOUNT

        return RawTransaction(
            email_id=email_id,
            date=txn_date,
            amount=signed_amount,
            description=description,
            account="TIMO",
            raw_text=text[:2000],
            is_internal=is_internal,
        )
