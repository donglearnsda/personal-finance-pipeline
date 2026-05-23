"""Parser for Vietcombank (VCB) HTML payment receipt emails."""

from __future__ import annotations

import logging
import os
import re
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Optional

from bs4 import BeautifulSoup
from dotenv import load_dotenv

from .base_parser import BaseParser, RawTransaction

load_dotenv()

logger = logging.getLogger(__name__)

_VCB_SENDER = os.getenv("VCB_EMAIL_SENDER", "vietcombank@vietcombank.com.vn")
_TIMO_ACCOUNT = os.getenv("TIMO_ACCOUNT_NUMBER", "")

# Vietnamese day-of-week → stripped (not needed for date parsing)
_VN_DATE_PATTERN = re.compile(
    r"(\d{2}:\d{2})\s+(?:Thứ\s+\S+|Chủ\s+Nhật)\s+(\d{2}/\d{2}/\d{4})",
    re.UNICODE,
)


def _parse_vn_date(text: str) -> Optional[date]:
    """Parse '19:47 Thứ Tư 20/05/2026' → date(2026, 5, 20)."""
    m = _VN_DATE_PATTERN.search(text)
    if not m:
        return None
    day, month, year = m.group(2).split("/")
    return date(int(year), int(month), int(day))


def _parse_amount(text: str) -> Optional[Decimal]:
    """Parse '5,000 VND' → Decimal('-5000') (outgoing = negative)."""
    cleaned = re.sub(r"[^\d]", "", text.replace(".", "").replace(",", ""))
    if not cleaned:
        return None
    try:
        return Decimal(cleaned) * Decimal("-1")
    except InvalidOperation:
        return None


def _find_row_value(soup: BeautifulSoup, *labels: str) -> str:
    """Find the value cell adjacent to any matching label cell."""
    for td in soup.find_all("td"):
        cell_text = td.get_text(separator=" ", strip=True)
        if any(label.lower() in cell_text.lower() for label in labels):
            sibling = td.find_next_sibling("td")
            if sibling:
                return sibling.get_text(separator=" ", strip=True)
    return ""


class VCBParser(BaseParser):
    """Parses VCB 'Biên lai chuyển tiền' HTML email receipts.

    VCB is used for salary receipt and Variable Cost spending. Transfers
    directed to the user's own Timo account are flagged as internal.
    """

    def can_parse(self, subject: str, sender: str) -> bool:
        return _VCB_SENDER.lower() in sender.lower() or "vietcombank" in sender.lower()

    def parse(
        self,
        email_id: str,
        body: str,
        html_body: str | None = None,
    ) -> RawTransaction | None:
        content = html_body or body
        if not content:
            logger.warning("VCB email %s has no content", email_id)
            return None

        soup = BeautifulSoup(content, "lxml")

        # ── Extract fields ────────────────────────────────────────────────────
        date_text = _find_row_value(soup, "Ngày, giờ giao dịch", "Trans. Date")
        amount_text = _find_row_value(soup, "Số tiền", "Amount")
        credit_account = _find_row_value(soup, "Tài khoản người hưởng", "Credit Account")
        beneficiary = _find_row_value(soup, "Tên người hưởng", "Beneficiary Name")
        beneficiary_bank = _find_row_value(soup, "Tên ngân hàng hưởng", "Beneficiary Bank")
        description = _find_row_value(soup, "Nội dung chuyển tiền", "Details of Payment")

        # ── Validate mandatory fields ─────────────────────────────────────────
        txn_date = _parse_vn_date(date_text)
        amount = _parse_amount(amount_text)

        if txn_date is None or amount is None:
            logger.warning(
                "VCB email %s: could not parse date=%r or amount=%r — skipping",
                email_id,
                date_text,
                amount_text,
            )
            return None

        # ── Internal transfer detection ───────────────────────────────────────
        # Strip spaces/dashes from account numbers before comparison
        normalised_credit = re.sub(r"[\s\-]", "", credit_account)
        is_internal = normalised_credit == _TIMO_ACCOUNT

        raw_text = soup.get_text(separator="\n", strip=True)[:2000]

        return RawTransaction(
            email_id=email_id,
            date=txn_date,
            amount=amount,
            description=description or f"VCB transfer to {beneficiary}",
            account="VCB",
            raw_text=raw_text,
            is_internal=is_internal,
            credit_account=normalised_credit or None,
            beneficiary=beneficiary or None,
            beneficiary_bank=beneficiary_bank or None,
        )
