"""Gmail API client with OAuth2 authentication and Fernet-encrypted credentials."""

from __future__ import annotations

import base64
import logging
import os
import tempfile
from pathlib import Path
from typing import Generator

from dotenv import load_dotenv
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

from src.utils.secrets import SecretsManager

load_dotenv()

logger = logging.getLogger(__name__)

_SCOPES = ["https://www.googleapis.com/auth/gmail.readonly"]
_TOKEN_PATH = Path("secrets/gmail_token.json")
_VCB_SENDER = os.getenv("VCB_EMAIL_SENDER", "vietcombank@vietcombank.com.vn")
_TIMO_SENDER = os.getenv("TIMO_EMAIL_SENDER", "no-reply@timo.vn")


class GmailClient:
    """Authenticated Gmail API wrapper.

    On first run the OAuth consent screen opens in a browser. The resulting
    token is cached at *secrets/gmail_token.json* (gitignored) so subsequent
    runs are silent.
    """

    def __init__(self, secrets_manager: SecretsManager | None = None) -> None:
        self._secrets = secrets_manager or SecretsManager()
        self._service = None

    # ------------------------------------------------------------------
    # Authentication
    # ------------------------------------------------------------------

    def _authenticate(self):
        """Return an authenticated Gmail API service object."""
        creds: Credentials | None = None

        if _TOKEN_PATH.exists():
            creds = Credentials.from_authorized_user_file(str(_TOKEN_PATH), _SCOPES)

        if not creds or not creds.valid:
            if creds and creds.expired and creds.refresh_token:
                creds.refresh(Request())
                logger.info("Gmail token refreshed")
            else:
                # Write decrypted credentials to a temp file for the OAuth flow
                with tempfile.NamedTemporaryFile(suffix=".json", delete=False) as tmp:
                    tmp_path = Path(tmp.name)

                try:
                    self._secrets.write_temp_credentials(tmp_path)
                    flow = InstalledAppFlow.from_client_secrets_file(str(tmp_path), _SCOPES)
                    creds = flow.run_local_server(port=0)
                    logger.info("Gmail OAuth flow completed")
                finally:
                    tmp_path.unlink(missing_ok=True)

            _TOKEN_PATH.parent.mkdir(parents=True, exist_ok=True)
            _TOKEN_PATH.write_text(creds.to_json())

        return build("gmail", "v1", credentials=creds)

    def _get_service(self):
        if self._service is None:
            self._service = self._authenticate()
        return self._service

    # ------------------------------------------------------------------
    # Email fetching
    # ------------------------------------------------------------------

    def search_messages(
        self,
        query: str,
        max_results: int = 100,
    ) -> list[dict]:
        """Return a list of message stubs matching *query* (Gmail search syntax)."""
        service = self._get_service()
        messages = []
        page_token = None

        try:
            while True:
                kwargs = {"userId": "me", "q": query, "maxResults": min(max_results, 500)}
                if page_token:
                    kwargs["pageToken"] = page_token

                result = service.users().messages().list(**kwargs).execute()
                batch = result.get("messages", [])
                messages.extend(batch)

                page_token = result.get("nextPageToken")
                if not page_token or len(messages) >= max_results:
                    break

        except HttpError as exc:
            logger.error("Gmail API error during search: %s", exc)
            raise

        return messages[:max_results]

    def fetch_vcb_messages(self, after_date: str | None = None) -> list[dict]:
        """Fetch unread VCB receipt emails (optionally after *after_date* YYYY/MM/DD)."""
        query = f"from:{_VCB_SENDER}"
        if after_date:
            query += f" after:{after_date.replace('-', '/')}"
        return self.search_messages(query)

    def fetch_timo_messages(self, after_date: str | None = None) -> list[dict]:
        """Fetch unread Timo notification emails."""
        query = f"from:{_TIMO_SENDER}"
        if after_date:
            query += f" after:{after_date.replace('-', '/')}"
        return self.search_messages(query)

    def get_email_content(self, message_id: str) -> tuple[str, str, str | None]:
        """Return (subject, plain_body, html_body) for a message ID."""
        service = self._get_service()
        try:
            msg = service.users().messages().get(
                userId="me", id=message_id, format="full"
            ).execute()
        except HttpError as exc:
            logger.error("Could not fetch message %s: %s", message_id, exc)
            raise

        subject = ""
        plain_body = ""
        html_body = None

        headers = msg.get("payload", {}).get("headers", [])
        for h in headers:
            if h["name"].lower() == "subject":
                subject = h["value"]
                break

        plain_body, html_body = self._extract_parts(msg.get("payload", {}))
        return subject, plain_body, html_body

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _extract_parts(self, payload: dict) -> tuple[str, str | None]:
        """Recursively extract plain and HTML parts from a Gmail message payload."""
        plain = ""
        html = None

        mime_type = payload.get("mimeType", "")
        body_data = payload.get("body", {}).get("data", "")

        if mime_type == "text/plain" and body_data:
            plain = base64.urlsafe_b64decode(body_data + "==").decode("utf-8", errors="replace")
        elif mime_type == "text/html" and body_data:
            html = base64.urlsafe_b64decode(body_data + "==").decode("utf-8", errors="replace")

        for part in payload.get("parts", []):
            sub_plain, sub_html = self._extract_parts(part)
            plain = plain or sub_plain
            html = html or sub_html

        return plain, html

    # ------------------------------------------------------------------
    # Convenience iterator
    # ------------------------------------------------------------------

    def iter_all_bank_emails(
        self, after_date: str | None = None
    ) -> Generator[tuple[str, str, str, str | None], None, None]:
        """Yield (message_id, bank, plain_body, html_body) for VCB + Timo emails."""
        for stub in self.fetch_vcb_messages(after_date):
            mid = stub["id"]
            _, plain, html = self.get_email_content(mid)
            yield mid, "VCB", plain, html

        for stub in self.fetch_timo_messages(after_date):
            mid = stub["id"]
            _, plain, html = self.get_email_content(mid)
            yield mid, "TIMO", plain, html
