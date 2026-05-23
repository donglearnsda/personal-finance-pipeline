"""Unit tests for the LLM classifier (mocked OpenAI API)."""

from __future__ import annotations

import json
from decimal import Decimal
from unittest.mock import MagicMock, patch

import pytest

from src.ingestion.classifier import ClassificationResult, TransactionClassifier


def _make_mock_response(bucket: str, confidence: float, reasoning: str):
    """Build a minimal mock openai ChatCompletion response."""
    tool_call = MagicMock()
    tool_call.function.arguments = json.dumps({
        "bucket": bucket,
        "confidence": confidence,
        "reasoning": reasoning,
    })

    message = MagicMock()
    message.tool_calls = [tool_call]

    choice = MagicMock()
    choice.message = message

    response = MagicMock()
    response.choices = [choice]
    return response


class TestTransactionClassifier:
    @patch("src.ingestion.classifier.OpenAI")
    def test_classify_high_confidence(self, mock_openai_cls):
        mock_client = MagicMock()
        mock_openai_cls.return_value = mock_client
        mock_client.chat.completions.create.return_value = _make_mock_response(
            "Variable Cost", 0.95, "Food expense"
        )

        classifier = TransactionClassifier(api_key="test-key")
        result = classifier.classify(1, "Bun bo Hue", Decimal("-85000"), "VCB", "2026-06-02")

        assert result.bucket == "Variable Cost"
        assert result.confidence == 0.95
        assert result.needs_review is False

    @patch("src.ingestion.classifier.OpenAI")
    def test_low_confidence_becomes_buffer(self, mock_openai_cls):
        mock_client = MagicMock()
        mock_openai_cls.return_value = mock_client
        mock_client.chat.completions.create.return_value = _make_mock_response(
            "Traveling", 0.55, "Uncertain"
        )

        classifier = TransactionClassifier(api_key="test-key")
        result = classifier.classify(2, "Taxi", Decimal("-300000"), "VCB", "2026-06-21")

        assert result.bucket == "Buffer"
        assert result.needs_review is True

    @patch("src.ingestion.classifier.OpenAI")
    def test_api_failure_returns_buffer(self, mock_openai_cls):
        mock_client = MagicMock()
        mock_openai_cls.return_value = mock_client
        mock_client.chat.completions.create.side_effect = Exception("API timeout")

        classifier = TransactionClassifier(api_key="test-key")
        results = classifier.classify_batch([
            {"id": 3, "description": "Test", "amount": -50000, "account": "VCB", "date": "2026-06-01"}
        ])

        assert len(results) == 1
        assert results[0].bucket == "Buffer"
        assert results[0].needs_review is True

    @patch("src.ingestion.classifier.OpenAI")
    def test_no_tool_calls_returns_buffer(self, mock_openai_cls):
        mock_client = MagicMock()
        mock_openai_cls.return_value = mock_client

        # Response with no tool_calls
        message = MagicMock()
        message.tool_calls = None
        choice = MagicMock()
        choice.message = message
        bad_response = MagicMock()
        bad_response.choices = [choice]
        mock_client.chat.completions.create.return_value = bad_response

        classifier = TransactionClassifier(api_key="test-key")
        result = classifier.classify(4, "Unknown", Decimal("-100000"), "TIMO", "2026-06-01")

        assert result.bucket == "Buffer"
        assert result.needs_review is True
