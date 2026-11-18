import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app.cli.assign_operator_device import (
	OperatorDeviceProvisioningError,
	provision_operator_device,
)
from app.repositories.operator_device_repository import is_device_assigned_to_operator
from app.repositories.operator_repository import create_operator_account

VALID_PASSWORD_HASH = "$argon2id$v=19$m=65536,t=3,p=4$c2FsdA$YWJj"


class OperatorDeviceProvisioningTests(unittest.TestCase):
	def setUp(self) -> None:
		self._temporary_directory = tempfile.TemporaryDirectory()
		self._database_environment = patch.dict(
			os.environ,
			{
				"AEGIS_DATABASE_PATH": str(
					Path(self._temporary_directory.name) / "provisioning.sqlite3"
				)
			},
		)
		self._database_environment.start()
		self.simulator = create_operator_account(
			"simulator-operator",
			VALID_PASSWORD_HASH,
			roles=("simulator",),
		)
		self.requester = create_operator_account(
			"requester-operator",
			VALID_PASSWORD_HASH,
			roles=("requester",),
		)

	def tearDown(self) -> None:
		self._database_environment.stop()
		self._temporary_directory.cleanup()

	def test_trusted_local_provisioning_assigns_device_to_simulator(self) -> None:
		provision_operator_device("SIMULATOR-OPERATOR", "motor-01")

		self.assertTrue(
			is_device_assigned_to_operator(self.simulator.operator_id, "motor-01")
		)

	def test_provisioning_refuses_operator_without_simulator_role(self) -> None:
		with self.assertRaises(OperatorDeviceProvisioningError) as error:
			provision_operator_device("requester-operator", "motor-01")

		self.assertEqual(error.exception.code, "SIMULATOR_ROLE_REQUIRED")
		self.assertFalse(
			is_device_assigned_to_operator(self.requester.operator_id, "motor-01")
		)

	def test_provisioning_rejects_unknown_operator_and_wildcard(self) -> None:
		with self.assertRaises(OperatorDeviceProvisioningError) as missing_error:
			provision_operator_device("unknown-operator", "motor-01")
		self.assertEqual(missing_error.exception.code, "OPERATOR_NOT_FOUND")

		with self.assertRaises(OperatorDeviceProvisioningError) as wildcard_error:
			provision_operator_device("simulator-operator", "*")
		self.assertEqual(wildcard_error.exception.code, "INVALID_DEVICE_ID")


if __name__ == "__main__":
	unittest.main()