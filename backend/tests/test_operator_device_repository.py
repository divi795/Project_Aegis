import os
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from app.repositories.operator_device_repository import (
	OperatorDeviceRepositoryError,
	assign_device_to_operator,
	get_operator_device_assignments,
	is_device_assigned_to_operator,
	revoke_device_from_operator,
)
from app.repositories.operator_repository import create_operator_account

VALID_PASSWORD_HASH = "$argon2id$v=19$m=65536,t=3,p=4$c2FsdA$YWJj"


class OperatorDeviceRepositoryTests(unittest.TestCase):
	def setUp(self) -> None:
		self._temporary_directory = tempfile.TemporaryDirectory()
		self._database_environment = patch.dict(
			os.environ,
			{
				"AEGIS_DATABASE_PATH": str(
					Path(self._temporary_directory.name) / "operator-devices.sqlite3"
				)
			},
		)
		self._database_environment.start()
		self.account = create_operator_account(
			"simulator-operator",
			VALID_PASSWORD_HASH,
			roles=("simulator",),
		)

	def tearDown(self) -> None:
		self._database_environment.stop()
		self._temporary_directory.cleanup()

	def test_assignment_is_explicit_exact_and_idempotent(self) -> None:
		self.assertFalse(
			is_device_assigned_to_operator(self.account.operator_id, "motor-01")
		)

		first = assign_device_to_operator(
			self.account.operator_id,
			"motor-01",
			now=datetime(2026, 11, 14, 12, 0, tzinfo=timezone.utc),
		)
		second = assign_device_to_operator(
			self.account.operator_id,
			"motor-01",
			now=datetime(2026, 11, 14, 13, 0, tzinfo=timezone.utc),
		)

		self.assertEqual(first.device_id, "motor-01")
		self.assertEqual(second.assigned_at, first.assigned_at)
		self.assertTrue(
			is_device_assigned_to_operator(self.account.operator_id, "motor-01")
		)
		self.assertFalse(
			is_device_assigned_to_operator(self.account.operator_id, "MOTOR-01")
		)
		self.assertEqual(
			[record.device_id for record in get_operator_device_assignments(self.account.operator_id)],
			["motor-01"],
		)

	def test_revocation_removes_only_the_exact_assignment(self) -> None:
		assign_device_to_operator(self.account.operator_id, "motor-01")
		assign_device_to_operator(self.account.operator_id, "motor-02")

		self.assertTrue(revoke_device_from_operator(self.account.operator_id, "motor-01"))
		self.assertFalse(is_device_assigned_to_operator(self.account.operator_id, "motor-01"))
		self.assertTrue(is_device_assigned_to_operator(self.account.operator_id, "motor-02"))
		self.assertFalse(revoke_device_from_operator(self.account.operator_id, "motor-01"))

	def test_wildcard_and_non_exact_device_ids_are_rejected(self) -> None:
		for device_id in ("*", "motor-*", "motor-01*"):
			with self.subTest(device_id=device_id):
				with self.assertRaises(OperatorDeviceRepositoryError) as error:
					assign_device_to_operator(self.account.operator_id, device_id)
				self.assertEqual(error.exception.code, "INVALID_DEVICE_ID")

	def test_assignment_requires_existing_operator(self) -> None:
		with self.assertRaises(OperatorDeviceRepositoryError) as error:
			assign_device_to_operator(uuid4(), "motor-01")
		self.assertEqual(error.exception.code, "OPERATOR_NOT_FOUND")


if __name__ == "__main__":
	unittest.main()