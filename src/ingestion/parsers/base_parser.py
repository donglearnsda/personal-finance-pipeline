"""Abstract base parser and shared transaction data model."""

from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import date
from decimal import Decimal
from typing import Optional

from pydantic import BaseModel, Field


class RawTransaction(BaseModel):
    """Parsed transaction ready for loading into raw_transactions table."""

    email_id: str = Field(..., description="Gmail message ID — used for deduplication")
    date: date
    amount: Decimal = Field(..., description="Negative = spending, positive = income/transfer-in")
    description: str
    account: str = Field(..., description="'VCB' or 'TIMO'")
    raw_text: str = Field(..., description="Original email body for audit trail")
    is_internal: bool = Field(
        default=False,
        description="True for own-account transfers (VCB→Timo) — excluded from analysis",
    )
    credit_account: Optional[str] = None   # destination account number (VCB only)
    beneficiary: Optional[str] = None
    beneficiary_bank: Optional[str] = None


class BaseParser(ABC):
    """Contract every bank parser must implement."""

    @abstractmethod
    def can_parse(self, subject: str, sender: str) -> bool:
        """Return True if this parser handles the given email."""

    @abstractmethod
    def parse(self, email_id: str, body: str, html_body: str | None = None) -> RawTransaction | None:
        """Parse email content and return a RawTransaction, or None to skip."""
