import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from app.core.config import get_settings
from app.integrations.device_gateway import DeviceGatewayError, SimulatedNodeMcuGateway
from app.repositories.operator_device_repository import assign_device_to_operator
from app.repositories.operator_repository import create_operator_account
from app.schemas.command import CommandRequest
from app.schemas.device_state import DeviceState
from app.schemas.safety import SafetyConfiguration
from app.services.auth_service import hash_password
from app.services.command_service import register_command
from app.services.execution_guard_service import evaluate_execution_eligibility
from app.services.heartbeat_service import record_heartbeat


class FailSafeTests(unittest.TestCase):
	def setUp(self) -> None:
		self._temp_dir = tempfile.TemporaryDirectory()
		self._db_patch = patch.dict(
			os.environ,
			{
				"AEGIS_DATABASE_PATH": str(Path(self._temp_dir.name) / "failsafe.sqlite3"),
				"AEGIS_SAFETY_MINIMUM_OPERATING_TEMPERATURE_C": "",
				"AEGIS_SAFETY_MAXIMUM_OPERATING_TEMPERATURE_C": "",
				"AEGIS_SAFETY_MAXIMUM_STATE_AGE_SECONDS": "",
			},
		)
		self._db_patch.start()
		get_settings.cache_clear()
		self.operator = create_operator_account(
			"failsafe-op",
			hash_password("failsafe-secret-pw"),
			roles=("requester", "simulator"),
		)
		assign_device_to_operator(self.operator.operator_id, "motor-01")

	def tearDown(self) -> None:
		get_settings.cache_clear()
		self._db_patch.stop()
		self._temp_dir.cleanup()

	def test_execution_guard_fails_closed_when_safety_config_is_unset(self) -> None:
		command_id = register_command(
			CommandRequest(
				agent_id="agent-01",
				action="inspect",
				target="motor-01",
				parameters={},
				requested_by=str(self.operator.operator_id),
			)
		)
		record_heartbeat(
			DeviceState(
				device_id="motor-01",
				connected=True,
				temperature=35.0,
				motor_running=False,
				emergency_stop=False,
				timestamp=datetime.now(timezone.utc),
			),
			provenance="OPERATOR_REPORTED",
			reporter_operator_id=self.operator.operator_id,
		)

		result = evaluate_execution_eligibility(command_id)
		self.assertEqual(result.status, "BLOCKED")
		self.assertEqual(result.reason_code, "SAFETY_GATE_SAFETY_CONFIGURATION_MISSING")

	def test_stale_telemetry_fails_closed(self) -> None:
		command_id = register_command(
			CommandRequest(
				agent_id="agent-01",
				action="inspect",
				target="motor-01",
				parameters={},
				requested_by=str(self.operator.operator_id),
			)
		)
		now = datetime.now(timezone.utc)
		record_heartbeat(
			DeviceState(
				device_id="motor-01",
				connected=True,
				temperature=35.0,
				motor_running=False,
				emergency_stop=False,
				timestamp=now - timedelta(seconds=300),
			),
			provenance="OPERATOR_REPORTED",
			reporter_operator_id=self.operator.operator_id,
		)
		config = SafetyConfiguration(
			minimum_operating_temperature_c=0.0,
			maximum_operating_temperature_c=85.0,
			maximum_state_age_seconds=60.0,
		)
		result = evaluate_execution_eligibility(command_id, config, now=now)
		self.assertEqual(result.status, "BLOCKED")
		self.assertEqual(result.reason_code, "SAFETY_GATE_DEVICE_STATE_STALE")

	def test_simulated_gateway_blocks_actuation_when_estop_tripped_or_disconnected(self) -> None:
		gateway = SimulatedNodeMcuGateway()
		gateway.apply_fault_preset("motor-01", "trip_estop")
		with self.assertRaises(DeviceGatewayError) as estop_err:
			gateway.execute_action(
				command_id=uuid4(),
				device_id="motor-01",
				action="start",
				parameters={},
			)
		self.assertEqual(estop_err.exception.code, "GATEWAY_EMERGENCY_STOP_ACTIVE")

		gateway.apply_fault_preset("motor-01", "clear_estop")
		gateway.apply_fault_preset("motor-01", "disconnect")
		with self.assertRaises(DeviceGatewayError) as disc_err:
			gateway.execute_action(
				command_id=uuid4(),
				device_id="motor-01",
				action="start",
				parameters={},
			)
		self.assertEqual(disc_err.exception.code, "GATEWAY_DEVICE_DISCONNECTED")


if __name__ == "__main__":
	unittest.main()
