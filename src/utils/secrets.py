"""Fernet-based credential encryption for Gmail OAuth secrets."""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken
from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger(__name__)

_ENCRYPTION_KEY_ENV = "ENCRYPTION_KEY"
_CREDENTIALS_PATH_ENV = "GMAIL_CREDENTIALS_PATH"
_ENCRYPTED_PATH_ENV = "GMAIL_ENCRYPTED_PATH"


class SecretsManager:
    """Encrypt and decrypt Gmail OAuth credentials using Fernet symmetric encryption."""

    def __init__(
        self,
        encryption_key: str | None = None,
        credentials_path: str | None = None,
        encrypted_path: str | None = None,
    ) -> None:
        raw_key = encryption_key or os.environ.get(_ENCRYPTION_KEY_ENV, "")
        if not raw_key:
            raise EnvironmentError(
                f"{_ENCRYPTION_KEY_ENV} is not set. "
                "Generate one with: python -c \"from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())\""
            )
        self._fernet = Fernet(raw_key.encode())
        self._credentials_path = Path(credentials_path or os.getenv(_CREDENTIALS_PATH_ENV, "secrets/gmail_credentials.json"))
        self._encrypted_path = Path(encrypted_path or os.getenv(_ENCRYPTED_PATH_ENV, "secrets/gmail_credentials.enc"))

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def encrypt_credentials(self) -> Path:
        """Encrypt the plain-text Gmail credentials file.

        Reads GMAIL_CREDENTIALS_PATH, writes Fernet-encrypted bytes to
        GMAIL_ENCRYPTED_PATH, then deletes the plain-text original.
        """
        if not self._credentials_path.exists():
            raise FileNotFoundError(f"Credentials not found: {self._credentials_path}")

        plain = self._credentials_path.read_bytes()
        encrypted = self._fernet.encrypt(plain)

        self._encrypted_path.parent.mkdir(parents=True, exist_ok=True)
        self._encrypted_path.write_bytes(encrypted)
        logger.info("Credentials encrypted → %s", self._encrypted_path)

        # Remove plain-text file so it is never accidentally committed
        self._credentials_path.unlink()
        logger.info("Plain-text credentials removed: %s", self._credentials_path)

        return self._encrypted_path

    def decrypt_credentials(self) -> dict:
        """Decrypt the encrypted credentials file and return the JSON dict."""
        if not self._encrypted_path.exists():
            raise FileNotFoundError(
                f"Encrypted credentials not found: {self._encrypted_path}. "
                "Run `make encrypt-creds` first."
            )
        try:
            encrypted = self._encrypted_path.read_bytes()
            plain = self._fernet.decrypt(encrypted)
            return json.loads(plain)
        except InvalidToken as exc:
            raise ValueError(
                "Failed to decrypt credentials — wrong ENCRYPTION_KEY?"
            ) from exc

    def write_temp_credentials(self, dest: Path) -> Path:
        """Write decrypted credentials to *dest* (for Gmail OAuth flow).

        The caller is responsible for deleting the file after use.
        """
        creds_dict = self.decrypt_credentials()
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(json.dumps(creds_dict))
        logger.debug("Temp credentials written to %s", dest)
        return dest

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    @staticmethod
    def generate_key() -> str:
        """Generate a new Fernet key (call once, store in .env)."""
        return Fernet.generate_key().decode()
