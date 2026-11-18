import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import jwt

from app.core.config import get_auth_settings
from app.repositories.operator_repository import (
	assign_operator_role,
	create_operator_account,
	set_operator_active,
)
from app.services.auth_service import (
	AuthenticationServiceError,
	JWT_ALGORITHM,
	authenticate_operator,
	hash_password,
	validate_access_token,
	verify_password,
)


class AuthenticationServiceTests(unittest.TestCase):
	SECRET = "test-only-signing-secret-that-is-at-least-32-bytes"
	ISSUER = "project-aegis-test"
	AUDIENCE = "project-aegis-test-api"

	def setUp(self) -> None:
		self._temporary_directory = tempfile.TemporaryDirectory()
		self._environment = patch.dict(
			os.environ,
			{
				"AEGIS_DATABASE_PATH": str(
					Path(self._temporary_directory.name) / "auth.sqlite3"
				),
				"AEGIS_AUTH_ENABLED": "true",
				"AEGIS_AUTH_JWT_SIGNING_SECRET": self.SECRET,
				"AEGIS_AUTH_JWT_ISSUER": self.ISSUER,
				"AEGIS_AUTH_JWT_AUDIENCE": self.AUDIENCE,
				"AEGIS_AUTH_ACCESS_TOKEN_EXPIRY_MINUTES": "5",
			},
		)
		self._environment.start()
		get_auth_settings.cache_clear()
		self.password = "local-test-password"
		self.account = create_operator_account(
			"test-operator",
			hash_password(self.password),
			roles=("requester",),
		)

	def tearDown(self) -> None:
		get_auth_settings.cache_clear()
		self._environment.stop()
		self._temporary_directory.cleanup()

	def test_password_hash_is_argon2_and_verifies_without_persisting_plaintext(self) -> None:
		password_hash = hash_password(self.password)

		self.assertTrue(password_hash.startswith("$argon2id$"))
		self.assertNotEqual(password_hash, self.password)
		self.assertTrue(verify_password(self.password, password_hash))
		self.assertFalse(verify_password("wrong-password", password_hash))
		self.assertFalse(verify_password(self.password, "not-a-hash"))

	def test_authentication_issues_fixed_algorithm_token_and_loads_roles(self) -> None:
		token = authenticate_operator(" TEST-OPERATOR ", self.password)
		header = jwt.get_unverified_header(token)
		claims = jwt.decode(
			token,
			self.SECRET,
			algorithms=[JWT_ALGORITHM],
			issuer=self.ISSUER,
			audience=self.AUDIENCE,
		)

		self.assertEqual(header["alg"], JWT_ALGORITHM)
		self.assertEqual(
			set(claims),
			{"sub", "iss", "aud", "iat", "exp"},
		)
		principal = validate_access_token(token)
		self.assertEqual(principal.operator_id, self.account.operator_id)
		self.assertEqual(principal.username, "test-operator")
		self.assertEqual(principal.roles, frozenset({"requester"}))
		self.assertTrue(principal.has_permission("commands:submit"))
		self.assertFalse(principal.has_permission("commands:approve"))

	def test_token_validation_loads_current_roles_not_token_roles(self) -> None:
		token = authenticate_operator("test-operator", self.password)
		assign_operator_role(self.account.operator_id, "approver")

		principal = validate_access_token(token)

		self.assertEqual(
			principal.roles,
			frozenset({"requester", "approver"}),
		)
		self.assertTrue(principal.has_permission("commands:approve"))

	def test_permissions_are_derived_from_database_roles(self) -> None:
		for role_name in ("approver", "simulator", "auditor", "operator_admin"):
			assign_operator_role(self.account.operator_id, role_name)
		token = authenticate_operator("test-operator", self.password)

		principal = validate_access_token(token)

		self.assertEqual(
			principal.permissions,
			frozenset(
				{
					"commands:submit",
					"commands:approve",
					"simulation:run",
					"device_state:read",
					"telemetry:write",
					"audit:read",
					"operators:manage",
				}
			),
		)

	def test_expired_malformed_and_wrong_signature_tokens_are_rejected(self) -> None:
		now = datetime.now(timezone.utc)
		valid_claims = {
			"sub": str(self.account.operator_id),
			"iss": self.ISSUER,
			"aud": self.AUDIENCE,
			"iat": now - timedelta(minutes=2),
			"exp": now - timedelta(minutes=1),
		}
		expired_token = jwt.encode(valid_claims, self.SECRET, algorithm=JWT_ALGORITHM)
		wrong_signature = jwt.encode(
			{**valid_claims, "exp": now + timedelta(minutes=1)},
			"different-signing-secret-that-is-also-long-enough",
			algorithm=JWT_ALGORITHM,
		)
		wrong_algorithm = jwt.encode(
			{**valid_claims, "exp": now + timedelta(minutes=1)},
			self.SECRET,
			algorithm="HS384",
		)

		for token in (
			expired_token,
			wrong_signature,
			wrong_algorithm,
			"not.a.jwt",
		):
			with self.subTest(token=token):
				with self.assertRaises(AuthenticationServiceError) as error:
					validate_access_token(token)
				self.assertEqual(error.exception.code, "INVALID_TOKEN")

	def test_wrong_issuer_and_audience_tokens_are_rejected(self) -> None:
		now = datetime.now(timezone.utc)
		base_claims = {
			"sub": str(self.account.operator_id),
			"iss": self.ISSUER,
			"aud": self.AUDIENCE,
			"iat": now,
			"exp": now + timedelta(minutes=2),
		}
		wrong_issuer = jwt.encode(
			{**base_claims, "iss": "wrong-issuer"},
			self.SECRET,
			algorithm=JWT_ALGORITHM,
		)
		wrong_audience = jwt.encode(
			{**base_claims, "aud": "wrong-audience"},
			self.SECRET,
			algorithm=JWT_ALGORITHM,
		)

		for token in (wrong_issuer, wrong_audience):
			with self.subTest(token=token):
				with self.assertRaises(AuthenticationServiceError) as error:
					validate_access_token(token)
				self.assertEqual(error.exception.code, "INVALID_TOKEN")

	def test_tokens_for_inactive_or_nonexistent_accounts_are_rejected(self) -> None:
		token = authenticate_operator("test-operator", self.password)
		set_operator_active(self.account.operator_id, False)
		with self.assertRaises(AuthenticationServiceError) as inactive_error:
			validate_access_token(token)
		self.assertEqual(inactive_error.exception.code, "INVALID_TOKEN")

		now = datetime.now(timezone.utc)
		missing_account_token = jwt.encode(
			{
				"sub": str(uuid4()),
				"iss": self.ISSUER,
				"aud": self.AUDIENCE,
				"iat": now,
				"exp": now + timedelta(minutes=2),
			},
			self.SECRET,
			algorithm=JWT_ALGORITHM,
		)
		with self.assertRaises(AuthenticationServiceError) as missing_error:
			validate_access_token(missing_account_token)
		self.assertEqual(missing_error.exception.code, "INVALID_TOKEN")

	def test_bad_password_and_unknown_username_have_same_failure(self) -> None:
		for username, password in (
			("test-operator", "wrong-password"),
			("missing-operator", self.password),
		):
			with self.subTest(username=username):
				with self.assertRaises(AuthenticationServiceError) as error:
					authenticate_operator(username, password)
				self.assertEqual(error.exception.code, "INVALID_CREDENTIALS")

	def test_authentication_fails_closed_when_enabled_configuration_is_invalid(self) -> None:
		with patch.dict(
			os.environ,
			{"AEGIS_AUTH_JWT_SIGNING_SECRET": ""},
		):
			get_auth_settings.cache_clear()
			with self.assertRaises(AuthenticationServiceError) as error:
				authenticate_operator("test-operator", self.password)
			self.assertEqual(
				error.exception.code,
				"AUTHENTICATION_CONFIGURATION_INVALID",
			)

	def test_disabled_authentication_does_not_issue_or_validate_tokens(self) -> None:
		with patch.dict(os.environ, {"AEGIS_AUTH_ENABLED": "false"}):
			get_auth_settings.cache_clear()
			with self.assertRaises(AuthenticationServiceError) as error:
				authenticate_operator("test-operator", self.password)
			self.assertEqual(error.exception.code, "AUTHENTICATION_DISABLED")


if __name__ == "__main__":
	unittest.main()