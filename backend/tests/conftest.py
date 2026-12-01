"""Test configuration.

autoledge loads its settings when it is first imported, so this file sets the
environment BEFORE any autoledge import (pytest loads conftest.py first). Real
environment variables beat .env files, so the tests never read
backend/.env.development and can never reach the shared dev database or Plaid.
Values already exported in your shell are overwritten on purpose.
"""

import os

import pytest
from cryptography.fernet import Fernet

from tests.support import TEST_DATABASE_URL, TEST_SUPABASE_URL

# Every field of autoledge.core.config.Settings, so none falls back to the file.
TEST_ENV = {
    "APP_ENV": "development",
    "ENVIRONMENT": "development",
    "DEBUG": "false",
    "DATABASE_URL": TEST_DATABASE_URL,
    "SUPABASE_URL": TEST_SUPABASE_URL,
    "CORS_ORIGINS": "http://localhost:5173",
    "PLAID_CLIENT_ID": "test-client-id",
    "PLAID_SECRET": "test-secret",
    "PLAID_COUNTRY_CODES": "CA,US",
    "PLAID_TOKEN_ENCRYPTION_KEY": Fernet.generate_key().decode(),
    # Blank parses to None (unset), and stops the env file from supplying one.
    "PLAID_WEBHOOK_URL": "",
}
os.environ.update(TEST_ENV)


@pytest.fixture(autouse=True)
def no_plaid_network(monkeypatch):
    """Tests never talk to Plaid: any attempt fails loudly."""
    from autoledge.services import plaid as plaid_service

    def refuse(*args, **kwargs):
        raise AssertionError("Tests must not call Plaid")

    monkeypatch.setattr(plaid_service, "client", refuse)
