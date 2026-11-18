import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from app.models.operator import OperatorAccountRecord
from app.repositories.operator_repository import (
	OperatorRepositoryError,
	assign_operator_role,
	create_operator_account,
	get_operator_account,
	get_operator_account_by_username,
	get_operator_roles,
	normalize_username,
	remove_operator_role,
	set_operator_active,
)

VALID_PASSWORD_HASH = "$argon2id$v=19$m=65536,t=3,p=4$c2FsdA$YWJj"


class OperatorRepositoryTests(unittest.TestCase):
	def setUp(self) -> None:
		self._temporary_directory = tempfile.TemporaryDirectory()
		self._database_environment = patch.dict(
			os.environ,
			{
				"AEGIS_DATABASE_PATH": str(
					Path(self._temporary_directory.name) / "operators.sqlite3"
				)
			},
		)
		self._database_environment.start()

	def tearDown(self) -> None:
		self._database_environment.stop()
		self._temporary_directory.cleanup()

	def create_account(self, **overrides: object) -> OperatorAccountRecord:
		values: dict[str, object] = {
			"username": "Alice",
			"password_hash": VALID_PASSWORD_HASH,
			"roles": ("requester",),
		}
		values.update(overrides)
		return create_operator_account(**values)

	def test_create_and_lookup_use_stable_id_and_normalized_username(self) -> None:
		account = self.create_account()

		self.assertEqual(account.username, "alice")
		self.assertIsNotNone(get_operator_account(account.operator_id))
		self.assertEqual(
			get_operator_account_by_username("  ALICE  ").operator_id,
			account.operator_id,
		)
		self.assertEqual(account.password_hash, VALID_PASSWORD_HASH)
		self.assertTrue(account.is_active)
		self.assertEqual(account.created_at.utcoffset(), timezone.utc.utcoffset(account.created_at))
		self.assertEqual(account.created_at, account.updated_at)

	def test_normalized_username_is_unique(self) -> None:
		self.create_account(username="Alice")

		with self.assertRaises(OperatorRepositoryError) as error:
			self.create_account(username="ALICE")

		self.assertEqual(error.exception.code, "USERNAME_ALREADY_EXISTS")
		self.assertEqual(normalize_username("  Ａlice "), "alice")

	def test_plaintext_password_is_rejected(self) -> None:
		with self.assertRaises(OperatorRepositoryError) as error:
			self.create_account(password_hash="plaintext-password")

		self.assertEqual(error.exception.code, "INVALID_PASSWORD_HASH")
		self.assertIsNone(get_operator_account_by_username("alice"))

	def test_roles_are_unique_validated_and_removable(self) -> None:
		account = self.create_account(roles=("requester", "approver", "requester"))

		assign_operator_role(account.operator_id, "approver")
		roles = get_operator_roles(account.operator_id)
		self.assertEqual(
			{record.role_name for record in roles},
			{"requester", "approver"},
		)
		self.assertEqual(len(roles), 2)

		remove_operator_role(account.operator_id, "approver")
		self.assertEqual(
			{record.role_name for record in get_operator_roles(account.operator_id)},
			{"requester"},
		)
		with self.assertRaises(OperatorRepositoryError) as error:
			assign_operator_role(account.operator_id, "device_admin")
		self.assertEqual(error.exception.code, "INVALID_ROLE")

	def test_role_assignment_requires_existing_operator(self) -> None:
		with self.assertRaises(OperatorRepositoryError) as error:
			assign_operator_role(uuid4(), "auditor")
		self.assertEqual(error.exception.code, "OPERATOR_NOT_FOUND")

	def test_operator_can_be_deactivated_and_updated_at_advances(self) -> None:
		created_at = datetime(2026, 11, 12, 12, 0, tzinfo=timezone.utc)
		account = self.create_account(now=created_at)
		updated = set_operator_active(
			account.operator_id,
			False,
			now=created_at + timedelta(seconds=1),
		)

		self.assertFalse(updated.is_active)
		self.assertGreater(updated.updated_at, updated.created_at)

	def test_unknown_operator_cannot_be_updated(self) -> None:
		with self.assertRaises(OperatorRepositoryError) as error:
			set_operator_active(uuid4(), False)
		self.assertEqual(error.exception.code, "OPERATOR_NOT_FOUND")


if __name__ == "__main__":
	unittest.main()