"""LLM-based transaction classifier using the OpenAI API with function calling."""

from __future__ import annotations

import csv
import json
import logging
import os
from decimal import Decimal
from pathlib import Path
from typing import Literal

from dotenv import load_dotenv
from openai import OpenAI
from pydantic import BaseModel, Field
from tenacity import retry, stop_after_attempt, wait_exponential

load_dotenv()

logger = logging.getLogger(__name__)

_ACCOUNT_MAP_PATH = Path(__file__).resolve().parent.parent.parent / "data" / "account_map.csv"


def _load_account_map() -> dict[str, str]:
    """Load account_number → bucket mapping from data/account_map.csv."""
    mapping: dict[str, str] = {}
    if not _ACCOUNT_MAP_PATH.exists():
        return mapping
    with _ACCOUNT_MAP_PATH.open(encoding="utf-8") as f:
        for row in csv.DictReader(f):
            acct = row.get("account_number", "").strip()
            bucket = row.get("bucket", "").strip()
            if acct and bucket:
                mapping[acct] = bucket
    logger.info("Loaded %d account → bucket mappings", len(mapping))
    return mapping


_ACCOUNT_MAP: dict[str, str] = _load_account_map()

_MODEL = os.getenv("CLASSIFIER_MODEL", "gpt-4o-mini")
_CONFIDENCE_THRESHOLD = 0.8

VALID_BUCKETS = [
    "Fixed Cost",
    "Variable Cost",
    "Gift",
    "Traveling",
    "Sport Event",
    "Buffer",
    "Emergency Fund",
    "Saving",
]

_SYSTEM_PROMPT = """You are a personal finance transaction classifier for a Vietnamese user.

Classify each transaction into exactly one bucket based on the description and amount.

BUCKETS AND RULES:
- Fixed Cost: Recurring bills — electricity, water, haircut, mobile internet, gym membership (from 2027), AI subscriptions, monthly mom allowance, department fund, football club fund
- Variable Cost: Food, coffee, groceries, clothes, spontaneous everyday purchases
- Gift: Weddings, birthdays, gifts to family/friends
- Traveling: Trips, hotels, flights, food while traveling
- Sport Event: Race entry tickets, running gear, accommodation for events
- Buffer: Unclear, ambiguous, or unclassifiable transactions
- Emergency Fund: Savings contribution explicitly for emergency fund
- Saving: Long-term investment or savings transfers

IMPORTANT CONTEXT:
- All transactions are from a Vietnamese user (NGUYEN VAN DONG) living in Vietnam
- VCB account = salary and Variable Cost spending only
- TIMO account = all other budget categories
- Amounts are in VND (Vietnamese Dong); typical meal ~50,000–150,000 VND
- If unsure, use Buffer with low confidence rather than guessing or alert for double check through telegram bot later

Respond only with the classify_transaction function — never with free text."""

_CLASSIFY_FUNCTION = {
    "type": "function",
    "function": {
        "name": "classify_transaction",
        "description": "Classify a bank transaction into a spending bucket",
        "parameters": {
            "type": "object",
            "properties": {
                "bucket": {
                    "type": "string",
                    "enum": VALID_BUCKETS,
                    "description": "The spending category bucket",
                },
                "confidence": {
                    "type": "number",
                    "minimum": 0.0,
                    "maximum": 1.0,
                    "description": "Confidence score 0.0–1.0",
                },
                "reasoning": {
                    "type": "string",
                    "description": "Brief explanation (1–2 sentences)",
                },
            },
            "required": ["bucket", "confidence", "reasoning"],
        },
    },
}


class ClassificationResult(BaseModel):
    """Structured result from the LLM classifier."""

    transaction_id: int
    bucket: str
    confidence: float = Field(ge=0.0, le=1.0)
    reasoning: str
    needs_review: bool = False
    event_id: int | None = None   # set for event-bucket txns matched to a planned_event


BucketType = Literal[
    "Fixed Cost", "Variable Cost", "Gift", "Traveling",
    "Sport Event", "Buffer", "Emergency Fund", "Saving",
]


class TransactionClassifier:
    """Classify transactions using OpenAI function calling for guaranteed structure."""

    def __init__(self, api_key: str | None = None, model: str = _MODEL) -> None:
        self._client = OpenAI(api_key=api_key or os.environ["OPENAI_API_KEY"])
        self._model = model

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=2, max=10),
        reraise=True,
    )
    def classify(
        self,
        transaction_id: int,
        description: str,
        amount: Decimal,
        account: str,
        txn_date: str,
    ) -> ClassificationResult:
        """Classify a single transaction.

        Sends description + amount to the model and parses the structured function call.
        Transactions with confidence < threshold are assigned to Buffer.
        """
        user_message = (
            f"Date: {txn_date}\n"
            f"Account: {account}\n"
            f"Amount: {abs(amount):,.0f} VND ({'spending' if amount < 0 else 'income/transfer'})\n"
            f"Description: {description}"
        )

        response = self._client.chat.completions.create(
            model=self._model,
            max_tokens=256,
            messages=[
                {"role": "system", "content": _SYSTEM_PROMPT},
                {"role": "user", "content": user_message},
            ],
            tools=[_CLASSIFY_FUNCTION],
            tool_choice={"type": "function", "function": {"name": "classify_transaction"}},
        )

        tool_calls = response.choices[0].message.tool_calls
        if not tool_calls:
            logger.error("No function call in classifier response for txn %d", transaction_id)
            return ClassificationResult(
                transaction_id=transaction_id,
                bucket="Buffer",
                confidence=0.0,
                reasoning="Classifier returned no structured output",
                needs_review=True,
            )

        inputs = json.loads(tool_calls[0].function.arguments)
        bucket: str = inputs["bucket"]
        confidence: float = float(inputs["confidence"])
        reasoning: str = inputs["reasoning"]

        # Low confidence → move to Buffer and flag for review
        needs_review = confidence < _CONFIDENCE_THRESHOLD
        if needs_review:
            logger.info(
                "Txn %d classified as Buffer (low confidence %.2f for %s): %s",
                transaction_id,
                confidence,
                bucket,
                description[:80],
            )
            bucket = "Buffer"

        return ClassificationResult(
            transaction_id=transaction_id,
            bucket=bucket,
            confidence=confidence,
            reasoning=reasoning,
            needs_review=needs_review,
        )

    def classify_batch(
        self,
        transactions: list[dict],
    ) -> list[ClassificationResult]:
        """Classify a list of transaction dicts.

        Each dict must have keys: id, description, amount, account, date.
        Optional key: credit_account (used for deterministic account-map lookup).

        Account-map hits skip the LLM entirely — confidence=1.0, needs_review=False.
        """
        results = []
        for txn in transactions:
            try:
                # ── 1. Deterministic lookup via account map ────────────────────
                credit_acct = (txn.get("credit_account") or "").strip()
                if credit_acct and credit_acct in _ACCOUNT_MAP:
                    bucket = _ACCOUNT_MAP[credit_acct]
                    logger.info(
                        "Txn %s: account-map hit %s → %s (skipping LLM)",
                        txn["id"], credit_acct, bucket,
                    )
                    results.append(ClassificationResult(
                        transaction_id=txn["id"],
                        bucket=bucket,
                        confidence=1.0,
                        reasoning=f"Matched known account {credit_acct} in account map",
                        needs_review=False,
                    ))
                    continue

                # ── 2. LLM fallback ────────────────────────────────────────────
                result = self.classify(
                    transaction_id=txn["id"],
                    description=txn["description"],
                    amount=Decimal(str(txn["amount"])),
                    account=txn["account"],
                    txn_date=str(txn["date"]),
                )
                results.append(result)

            except Exception:
                logger.exception("Failed to classify txn %s", txn.get("id"))
                results.append(
                    ClassificationResult(
                        transaction_id=txn["id"],
                        bucket="Buffer",
                        confidence=0.0,
                        reasoning="Classification failed — exception during API call",
                        needs_review=True,
                    )
                )
        return results

    def assign_event_ids(
        self,
        transactions: list[dict],
        planned_events: list[dict],
    ) -> dict[int, int | None]:
        """For event-bucket transactions, ask LLM which planned event each belongs to.

        Args:
            transactions: list of dicts with keys id, description, date, amount, bucket.
                          Only Traveling / Gift / Sport Event buckets are processed.
            planned_events: list of dicts with keys id, name, bucket, planned_month, notes.

        Returns:
            dict mapping transaction_id → event_id (or None if unresolvable).
        """
        _EVENT_BUCKETS = {"Traveling", "Gift", "Sport Event"}

        # Build per-bucket event lists for the prompt
        events_by_bucket: dict[str, list[dict]] = {}
        for ev in planned_events:
            b = ev.get("bucket", "")
            events_by_bucket.setdefault(b, []).append(ev)

        results: dict[int, int | None] = {}

        for txn in transactions:
            bucket = txn.get("bucket", "")
            if bucket not in _EVENT_BUCKETS:
                continue

            candidate_events = events_by_bucket.get(bucket, [])
            if not candidate_events:
                results[txn["id"]] = None
                continue

            # Build event list string for prompt
            events_str = "\n".join(
                f"  - id={ev['id']}: \"{ev['name']}\" "
                f"(month: {str(ev['planned_month'])[:7]}"
                f"{', notes: ' + ev['notes'] if ev.get('notes') else ''})"
                for ev in candidate_events
            )

            user_msg = (
                f"Transaction:\n"
                f"  Date: {txn['date']}\n"
                f"  Amount: {abs(float(txn['amount'])):,.0f} VND\n"
                f"  Description: {txn['description']}\n\n"
                f"Planned {bucket} events:\n{events_str}\n\n"
                f"Which event_id does this transaction belong to? "
                f"Return null if the description is too ambiguous to decide confidently."
            )

            _assign_fn = {
                "type": "function",
                "function": {
                    "name": "assign_event",
                    "description": "Assign a transaction to a planned event",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "event_id": {
                                "type": ["integer", "null"],
                                "description": "The id of the matching planned event, or null",
                            },
                            "confidence": {"type": "number", "minimum": 0.0, "maximum": 1.0},
                            "reasoning": {"type": "string"},
                        },
                        "required": ["event_id", "confidence", "reasoning"],
                    },
                },
            }

            try:
                resp = self._client.chat.completions.create(
                    model=self._model,
                    max_tokens=128,
                    messages=[
                        {
                            "role": "system",
                            "content": (
                                "You help a Vietnamese user assign bank transactions to their "
                                "planned travel/event budget. Match based on description keywords "
                                "(destination names, ticket types, hotel names). "
                                "Return null when genuinely uncertain — do not guess."
                            ),
                        },
                        {"role": "user", "content": user_msg},
                    ],
                    tools=[_assign_fn],
                    tool_choice={"type": "function", "function": {"name": "assign_event"}},
                )
                tool_calls = resp.choices[0].message.tool_calls
                if tool_calls:
                    out = json.loads(tool_calls[0].function.arguments)
                    event_id = out.get("event_id")
                    confidence = float(out.get("confidence", 0))
                    # Only accept if confidence is high enough
                    results[txn["id"]] = event_id if (event_id and confidence >= 0.75) else None
                    logger.info(
                        "Txn %s (%s): assigned to event_id=%s (conf=%.2f)",
                        txn["id"], txn["description"][:50], results[txn["id"]], confidence,
                    )
                else:
                    results[txn["id"]] = None
            except Exception:
                logger.exception("Event assignment failed for txn %s", txn["id"])
                results[txn["id"]] = None

        return results
