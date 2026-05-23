"""Unit tests for VCB and Timo email parsers."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from src.ingestion.parsers.timo_parser import TimoParser
from src.ingestion.parsers.vcb_parser import VCBParser


class TestVCBParser:
    def setup_method(self):
        self.parser = VCBParser()

    def test_can_parse_vcb_sender(self):
        assert self.parser.can_parse("", "vietcombank@vietcombank.com.vn") is True

    def test_cannot_parse_timo_sender(self):
        assert self.parser.can_parse("", "no-reply@timo.vn") is False

    def test_parse_normal_transaction(self, sample_vcb_html):
        txn = self.parser.parse("email_001", body="", html_body=sample_vcb_html)
        assert txn is not None
        assert txn.date == date(2026, 5, 20)
        assert txn.amount == Decimal("-5000")
        assert txn.account == "VCB"
        assert txn.is_internal is False
        assert txn.email_id == "email_001"

    def test_parse_internal_transfer(self, sample_vcb_internal_html):
        txn = self.parser.parse("email_002", body="", html_body=sample_vcb_internal_html)
        assert txn is not None
        assert txn.is_internal is True

    def test_parse_returns_none_on_empty(self):
        result = self.parser.parse("email_bad", body="", html_body="")
        assert result is None

    def test_amount_is_negative(self, sample_vcb_html):
        txn = self.parser.parse("email_001", body="", html_body=sample_vcb_html)
        assert txn is not None
        assert txn.amount < 0


class TestTimoParser:
    def setup_method(self):
        self.parser = TimoParser()

    def test_can_parse_timo_sender(self):
        assert self.parser.can_parse("", "no-reply@timo.vn") is True

    def test_cannot_parse_vcb_sender(self):
        assert self.parser.can_parse("", "vietcombank@vietcombank.com.vn") is False

    def test_parse_internal_credit(self, sample_timo_credit_text):
        txn = self.parser.parse("email_timo_001", body=sample_timo_credit_text)
        assert txn is not None
        assert txn.is_internal is True
        assert txn.amount > 0  # incoming = positive
        assert txn.date == date(2026, 5, 18)

    def test_parse_external_debit(self, sample_timo_debit_text):
        txn = self.parser.parse("email_timo_002", body=sample_timo_debit_text)
        assert txn is not None
        assert txn.is_internal is False
        assert txn.amount == Decimal("-500000")
        assert txn.account == "TIMO"
        assert txn.date == date(2026, 5, 20)

    def test_parse_returns_none_on_empty(self):
        result = self.parser.parse("email_bad", body="", html_body="")
        assert result is None

    def test_description_extracted(self, sample_timo_debit_text):
        txn = self.parser.parse("email_timo_002", body=sample_timo_debit_text)
        assert txn is not None
        assert "chay bo" in txn.description.lower() or len(txn.description) > 10
