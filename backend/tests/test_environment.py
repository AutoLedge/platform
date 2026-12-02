"""The test environment is the test environment, whatever is on this machine."""

import pytest

from tests.support import TEST_SUPABASE_URL, assert_local_test_database


def test_settings_come_from_the_test_environment():
    from autoledge.core.config import settings

    assert settings.SUPABASE_URL == TEST_SUPABASE_URL
    assert settings.ENVIRONMENT == "development"
    assert settings.PLAID_WEBHOOK_URL is None
    # Local test database only.
    assert_local_test_database(settings.DATABASE_URL.get_secret_value())


def test_plaid_cannot_be_called():
    from autoledge.services import plaid as plaid_service

    with pytest.raises(AssertionError):
        plaid_service.client()
