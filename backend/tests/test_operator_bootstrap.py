import io
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from app.cli.create_operator import (
	OperatorBootstrapError,
	main,
	provision_operator,
)
from app.repositories.operator_repository import (
	get_operator_account_by_username,
	get_operator_roles,
)
from app.services.auth_service import verify_password
from app.db.session import get_connection


class OperatorBootstrapTests(unittest.TestCase):
	def setUp(self) -> None:
		self._temporary_directory = tempfile.TemporaryDirectory()
		self._database_environment = patch.dict(
			os.environ,
			{
				"AEGIS_DATABASE_PATH": str(
					Path(self._temporary_directory.name) / "bootstrap.sqlite3"
				)
			},
		)
		self._database_environment.start()

	def tearDown(self) -> None:
		self._database_environment.stop()
		self._temporary_directory.cleanup()

	def test_successful_operator_creation_stores_argon2_hash_and_roles(self) -> None:
		password = "bootstrap-test-password"
		account = provision_operator(
			"First.Operator",
			password,
			password,
			("operator_admin", "approver"),
		)
		stored_account = get_operator_account_by_username("first.operator")

		self.assertEqual(account.username, "first.operator")
		self.assertIsNotNone(stored_account)
		self.assertTrue(stored_account.password_hash.startswith("$argon2id$"))
		self.assertNotEqual(stored_account.password_hash, password)
		self.assertTrue(verify_password(password, stored_account.password_hash))
		self.assertEqual(
			{role.role_name for role in get_operator_roles(account.operator_id)},
			{"operator_admin", "approver"},
		)

	def test_duplicate_username_is_rejected_without_new_account(self) -> None:
		first_account = provision_operator(
			"duplicate.operator",
			"password-one",
			"password-one",
			("requester",),
		)
		with self.assertRaises(OperatorBootstrapError) as error:
			provision_operator(
				"DUPLICATE.OPERATOR",
				"password-two",
				"password-two",
				("auditor",),
			)

		self.assertEqual(error.exception.code, "USERNAME_ALREADY_EXISTS")
		roles = get_operator_roles(first_account.operator_id)
		self.assertEqual({role.role_name for role in roles}, {"requester"})

	def test_invalid_role_is_rejected_before_password_hashing_or_storage(self) -> None:
		with patch("app.cli.create_operator.hash_password") as hash_password:
			with self.assertRaises(OperatorBootstrapError) as error:
				provision_operator(
					"invalid-role.operator",
					"bootstrap-test-password",
					"bootstrap-test-password",
					("superuser",),
				)

		hash_password.assert_not_called()
		self.assertEqual(error.exception.code, "INVALID_ROLE")
		self.assertIsNone(get_operator_account_by_username("invalid-role.operator"))

	def test_password_confirmation_mismatch_does_not_store_account(self) -> None:
		with patch("app.cli.create_operator.hash_password") as hash_password:
			with self.assertRaises(OperatorBootstrapError) as error:
				provision_operator(
					"mismatch.operator",
					"password-one",
					"password-two",
					("requester",),
				)

		hash_password.assert_not_called()
		self.assertEqual(error.exception.code, "PASSWORD_CONFIRMATION_MISMATCH")
		self.assertIsNone(get_operator_account_by_username("mismatch.operator"))

	def test_cli_hides_password_prompts_and_never_prints_password_or_hash(self) -> None:
		visible_inputs = iter(("cli.operator", "requester,auditor"))
		hidden_inputs = iter(("cli-secret-password", "cli-secret-password"))
		output = io.StringIO()
		with redirect_stdout(output):
			result = main(
				input_func=lambda prompt: next(visible_inputs),
				password_prompt=lambda prompt: next(hidden_inputs),
			)

		self.assertEqual(result, 0)
		self.assertNotIn("cli-secret-password", output.getvalue())
		self.assertNotIn("$argon2id$", output.getvalue())
		self.assertIn("cli.operator", output.getvalue())

	def test_cli_invalid_role_returns_failure_without_creating_account(self) -> None:
		visible_inputs = iter(("cli-invalid.operator", "root"))
		hidden_inputs = iter(("cli-secret-password", "cli-secret-password"))
		output = io.StringIO()
		with redirect_stdout(output):
			result = main(
				input_func=lambda prompt: next(visible_inputs),
				password_prompt=lambda prompt: next(hidden_inputs),
			)

		self.assertEqual(result, 1)
		self.assertNotIn("cli-secret-password", output.getvalue())
		self.assertIsNone(get_operator_account_by_username("cli-invalid.operator"))

	def test_bootstrap_does_not_store_token_or_plaintext_password(self) -> None:
		password = "not-a-token-or-plaintext-storage"
		account = provision_operator(
			"storage-check.operator",
			password,
			password,
			("requester",),
		)
		connection = get_connection()
		try:
			columns = {
				row["name"]
				for row in connection.execute("PRAGMA table_info(operator_accounts)")
			}
			stored_value = connection.execute(
				"SELECT password_hash FROM operator_accounts WHERE operator_id = ?",
				(str(account.operator_id),),
			).fetchone()["password_hash"]
		finally:
			connection.close()

		self.assertIn("password_hash", columns)
		self.assertNotIn("jwt_token", columns)
		self.assertNotEqual(stored_value, password)
		self.assertTrue(stored_value.startswith("$argon2id$"))


if __name__ == "__main__":
	unittest.main()