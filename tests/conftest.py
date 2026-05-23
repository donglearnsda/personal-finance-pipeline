"""Shared pytest fixtures."""

from __future__ import annotations

import os
from datetime import date
from decimal import Decimal

import pytest

# Set fake account numbers before any parser modules are imported at module level.
# Real account numbers must never appear in committed test files.
os.environ.setdefault("VCB_ACCOUNT_NUMBER", "0491000000000")
os.environ.setdefault("TIMO_ACCOUNT_NUMBER", "9021000000000")

from src.utils.db import DBManager


@pytest.fixture(scope="session")
def in_memory_db() -> DBManager:
    """Session-scoped in-memory DuckDB — shared across the test session.
    Use for read-heavy or additive tests (parsers, loader round-trips).
    """
    db = DBManager(db_path=":memory:")
    db.init_schema()
    return db


@pytest.fixture
def clean_db() -> DBManager:
    """Function-scoped in-memory DuckDB — fresh schema for every test.
    Use for tests that need a predictable, empty starting state (alert rules).
    """
    db = DBManager(db_path=":memory:")
    db.init_schema()
    return db


@pytest.fixture
def sample_vcb_html() -> str:
    """Minimal VCB payment receipt HTML for parser tests."""
    return """
    <html><body>
    <table>
      <tr><td><b>Ngày, giờ giao dịch</b><br/>Trans. Date, Time</td><td>19:47 Thứ Tư 20/05/2026</td></tr>
      <tr><td><b>Tài khoản nguồn</b><br/>Debit Account</td><td>0491000000000</td></tr>
      <tr><td><b>Tài khoản người hưởng</b><br/>Credit Account</td><td>031031969</td></tr>
      <tr><td><b>Tên người hưởng</b><br/>Beneficiary Name</td><td>NGUYEN VAN NHANH</td></tr>
      <tr><td><b>Tên ngân hàng hưởng</b><br/>Beneficiary Bank Name</td><td>Ngân hàng Quân Đội</td></tr>
      <tr><td><b>Số tiền</b><br/>Amount</td><td>5,000 VND</td></tr>
      <tr><td><b>Nội dung chuyển tiền</b><br/>Details of Payment</td><td>NGUYEN VAN DONG chuyen tien</td></tr>
    </table>
    </body></html>
    """


@pytest.fixture
def sample_vcb_internal_html() -> str:
    """VCB email for an internal VCB→Timo transfer."""
    return """
    <html><body>
    <table>
      <tr><td><b>Ngày, giờ giao dịch</b></td><td>18:00 Thứ Hai 18/05/2026</td></tr>
      <tr><td><b>Tài khoản nguồn</b></td><td>0491000000000</td></tr>
      <tr><td><b>Tài khoản người hưởng</b></td><td>9021000000000</td></tr>
      <tr><td><b>Tên người hưởng</b></td><td>NGUYEN VAN DONG</td></tr>
      <tr><td><b>Tên ngân hàng hưởng</b></td><td>BVBANK TIMO</td></tr>
      <tr><td><b>Số tiền</b></td><td>3,293,000 VND</td></tr>
      <tr><td><b>Nội dung chuyển tiền</b></td><td>NGUYEN VAN DONG chuyen tien</td></tr>
    </table>
    </body></html>
    """


@pytest.fixture
def sample_timo_credit_text() -> str:
    """Timo email for incoming salary transfer (internal)."""
    return (
        "Tài khoản Spend Account vừa tăng 3.293.000 VND vào 18/05/2026 22:40. "
        "Số dư hiện tại: 3.293.000 VND.\n"
        "Mô tả: MBVCB.14284820707.6138BFTVG2DDIFD9.NGUYEN VAN DONG chuyen tien."
        "CT tu 0491000000000 NGUYEN VAN DONG toi 9021000000000 NGUYEN VAN DONG tai BVBANK TIMO."
    )


@pytest.fixture
def sample_timo_debit_text() -> str:
    """Timo email for an outgoing spending transaction."""
    return (
        "Tài khoản Spend Account vừa giảm 500.000 VND vào 20/05/2026 09:15. "
        "Số dư hiện tại: 2.793.000 VND.\n"
        "Mô tả: Phi dang ky chay bo Ha Noi Marathon 2026."
    )
