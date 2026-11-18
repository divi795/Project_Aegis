import os
from unittest.mock import patch
from uuid import UUID

from app.core.config import get_auth_settings
from app.repositories.operator_repository import create_operator_account
from app.services.auth_service import authenticate_operator, hash_password

TEST_PASSWORD = "test-api-operator-password"
TEST_PASSWORD_HASH = hash_password(TEST_PASSWORD)
TEST_AUTH_CONFIGURATION = {
	"AEGIS_AUTH_ENABLED": "true",
	"AEGIS_AUTH_JWT_SIGNING_SECRET": "test-api-signing-secret-that-is-at-least-32-bytes",
	"AEGIS_AUTH_JWT_ISSUER": "project-aegis-api-tests",
	"AEGIS_AUTH_JWT_AUDIENCE": "project-aegis-api-test-client",
	"AEGIS_AUTH_ACCESS_TOKEN_EXPIRY_MINUTES": "5",
}
ALL_BUSINESS_ROLES = ("requester", "approver", "simulator", "auditor")


def start_test_authentication():
	patcher = patch.dict(os.environ, TEST_AUTH_CONFIGURATION)
	patcher.start()
	get_auth_settings.cache_clear()
	return patcher


def stop_test_authentication(patcher) -> None:
	get_auth_settings.cache_clear()
	patcher.stop()


def create_test_operator(
	username: str,
	roles: tuple[str, ...] = ALL_BUSINESS_ROLES,
) -> tuple[str, UUID]:
	account = create_operator_account(
		username,
		TEST_PASSWORD_HASH,
		roles=roles,
	)
	return authenticate_operator(username, TEST_PASSWORD), account.operator_id
