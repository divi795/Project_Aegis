import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch
from uuid import UUID, uuid4

from app.core.config import get_settings
from app.db.session import get_connection
from app.repositories.approval_repository import get_decision
from app.repositories.audit_repository import get_events_for_command
from app.repositories.device_state_repository import save_device_state
from app.schemas.approval import ApprovalSubmission
from app.schemas.command import CommandRequest
from app.schemas.device_state import DeviceState, TelemetryProvenance
from app.schemas.safety import SafetyConfiguration
from app.services.approval_service import submit_decision
from app.services.command_service import register_command
from app.services.execution_guard_service import evaluate_execution_eligibility
from app.services.heartbeat_service import record_heartbeat


class ExecutionGuardServiceTests(unittest.TestCase):
	EVALUATION_TIME = datetime(2026, 11, 11, 12, 0, tzinfo=timezone.utc)

	def setUp(self) -> None:
		self._temporary_directory = tempfile.TemporaryDirectory()
		self.operator_id = uuid4()
		self._database_environment = patch.dict(
			os.environ,
			{
				"AEGIS_DATABASE_PATH": str(
					Path(self._temporary_directory.name) / "execution-guard.sqlite3"
				)
			},
		)
		self._database_environment.start()

	def tearDown(self) -> None:
		self._database_environment.stop()
		self._temporary_directory.cleanup()

	def save_state(
		self,
		state: DeviceState,
		provenance: TelemetryProvenance = "OPERATOR_REPORTED",
		reporter_operator_id: UUID | None = None,
	):
		op_id = reporter_operator_id or (self.operator_id if provenance == "OPERATOR_REPORTED" else None)
		return save_device_state(state, provenance=provenance, reporter_operator_id=op_id)

	def record_state(
		self,
		state: DeviceState,
		provenance: TelemetryProvenance = "OPERATOR_REPORTED",
		reporter_operator_id: UUID | None = None,
	):
		op_id = reporter_operator_id or (self.operator_id if provenance == "OPERATOR_REPORTED" else None)
		return record_heartbeat(state, provenance=provenance, reporter_operator_id=op_id)

	def create_command(self, action: str = "start"):
		return register_command(
			CommandRequest(
				agent_id="agent-01",
				action=action,
				target="device-01",
				parameters={},
				requested_by="requester-01",
			)
		)

	def approve_command(self, command_id) -> None:
		submit_decision(
			command_id,
			ApprovalSubmission(
				decision="APPROVE",
				operator_id="operator-01",
				reason="Reviewed for execution eligibility.",
			),
		)

	def make_state(self, **overrides: object) -> DeviceState:
		data: dict[str, object] = {
			"device_id": "device-01",
			"connected": True,
			"temperature": 40.0,
			"motor_running": False,
			"emergency_stop": False,
			"timestamp": self.EVALUATION_TIME,
		}
		data.update(overrides)
		return DeviceState.model_validate(data)

	def make_configuration(self) -> SafetyConfiguration:
		return SafetyConfiguration(
			minimum_operating_temperature_c=10.0,
			maximum_operating_temperature_c=80.0,
			maximum_state_age_seconds=30.0,
		)

	def evaluate(
		self,
		command_id,
		safety_configuration: SafetyConfiguration | None = None,
	):
		return evaluate_execution_eligibility(
			command_id,
			self.make_configuration()
			if safety_configuration is None
			else safety_configuration,
			now=self.EVALUATION_TIME,
		)

	def test_approved_safe_command_is_execution_eligible_without_execution(self) -> None:
		command_id = self.create_command()
		self.approve_command(command_id)
		self.record_state(self.make_state())

		result = self.evaluate(command_id)

		self.assertEqual(result.status, "EXECUTION_ELIGIBLE")
		self.assertEqual(result.reason_code, "SAFETY_CHECKS_PASSED")
		self.assertIn("No command was executed", result.reason)

	def test_allow_command_without_approval_is_execution_eligible(self) -> None:
		command_id = self.create_command(action="inspect")
		self.record_state(self.make_state())

		result = self.evaluate(command_id)

		self.assertEqual(result.status, "EXECUTION_ELIGIBLE")
		self.assertEqual(result.reason_code, "SAFETY_CHECKS_PASSED")
		self.assertIsNone(get_decision(command_id))

	def test_guard_loads_central_safety_configuration_when_omitted(self) -> None:
		command_id = self.create_command()
		self.approve_command(command_id)
		self.save_state(self.make_state())
		environment = {
			"AEGIS_SAFETY_MINIMUM_OPERATING_TEMPERATURE_C": "10",
			"AEGIS_SAFETY_MAXIMUM_OPERATING_TEMPERATURE_C": "80",
			"AEGIS_SAFETY_MAXIMUM_STATE_AGE_SECONDS": "30",
		}
		try:
			with patch.dict(os.environ, environment):
				get_settings.cache_clear()
				result = evaluate_execution_eligibility(
					command_id,
					now=self.EVALUATION_TIME,
				)
		finally:
			get_settings.cache_clear()

		self.assertEqual(result.status, "EXECUTION_ELIGIBLE")

	def test_approved_unsafe_command_is_blocked_and_audited(self) -> None:
		command_id = self.create_command()
		self.approve_command(command_id)
		self.save_state(self.make_state(emergency_stop=True))

		result = self.evaluate(command_id)

		self.assertEqual(result.status, "BLOCKED")
		self.assertEqual(result.reason_code, "SAFETY_GATE_EMERGENCY_STOP_ACTIVE")
		events = get_events_for_command(command_id)
		self.assertEqual(events[-1].event_type, "COMMAND_DECISION")
		self.assertEqual(events[-1].decision, "DENY")
		self.assertEqual(
			events[-1].reason_code,
			"SAFETY_GATE_EMERGENCY_STOP_ACTIVE",
		)

	def test_approved_command_with_disconnected_device_is_blocked_and_audited(self) -> None:
		command_id = self.create_command()
		self.approve_command(command_id)
		self.save_state(self.make_state(connected=False))

		result = evaluate_execution_eligibility(
			command_id,
			self.make_configuration(),
			now=self.EVALUATION_TIME,
		)

		self.assertEqual(result.status, "BLOCKED")
		self.assertIn(
			result.reason_code,
			{"DEVICE_DISCONNECTED", "SAFETY_GATE_DEVICE_DISCONNECTED"},
		)
		event = get_events_for_command(command_id)[-1]
		self.assertEqual(event.event_type, "COMMAND_DECISION")
		self.assertEqual(event.decision, "DENY")
		self.assertEqual(event.reason_code, "SAFETY_GATE_DEVICE_DISCONNECTED")

	def test_approved_command_with_stale_device_state_is_blocked_and_audited(self) -> None:
		command_id = self.create_command()
		self.approve_command(command_id)
		stale_timestamp = self.EVALUATION_TIME - timedelta(seconds=30.1)
		self.save_state(self.make_state(timestamp=stale_timestamp))
		configuration = SafetyConfiguration(
			minimum_operating_temperature_c=10.0,
			maximum_operating_temperature_c=80.0,
			maximum_state_age_seconds=30.0,
		)

		result = evaluate_execution_eligibility(
			command_id,
			configuration,
			now=self.EVALUATION_TIME,
		)

		self.assertEqual(result.status, "BLOCKED")
		self.assertIn(
			result.reason_code,
			{"DEVICE_STATE_STALE", "SAFETY_GATE_DEVICE_STATE_STALE"},
		)
		event = get_events_for_command(command_id)[-1]
		self.assertEqual(event.decision, "DENY")
		self.assertEqual(event.reason_code, "SAFETY_GATE_DEVICE_STATE_STALE")

	def test_newer_heartbeat_restores_freshness_without_bypassing_safety_checks(self) -> None:
		command_id = self.create_command()
		self.approve_command(command_id)
		configuration = self.make_configuration()
		self.record_state(
			self.make_state(
				timestamp=self.EVALUATION_TIME - timedelta(seconds=30.1)
			)
		)

		stale_result = evaluate_execution_eligibility(
			command_id,
			configuration,
			now=self.EVALUATION_TIME,
		)
		self.record_state(
			self.make_state(
				timestamp=self.EVALUATION_TIME - timedelta(seconds=1)
			)
		)
		fresh_result = evaluate_execution_eligibility(
			command_id,
			configuration,
			now=self.EVALUATION_TIME,
		)
		self.record_state(
			self.make_state(
				emergency_stop=True,
				timestamp=self.EVALUATION_TIME,
			)
		)
		unsafe_result = evaluate_execution_eligibility(
			command_id,
			configuration,
			now=self.EVALUATION_TIME,
		)

		self.assertEqual(stale_result.status, "BLOCKED")
		self.assertEqual(stale_result.reason_code, "SAFETY_GATE_DEVICE_STATE_STALE")
		self.assertEqual(fresh_result.status, "EXECUTION_ELIGIBLE")
		self.assertEqual(unsafe_result.status, "BLOCKED")
		self.assertEqual(unsafe_result.reason_code, "SAFETY_GATE_EMERGENCY_STOP_ACTIVE")
		self.assertEqual(get_events_for_command(command_id)[-1].decision, "DENY")

	def test_rejected_command_is_never_execution_eligible(self) -> None:
		command_id = self.create_command()
		submit_decision(
			command_id,
			ApprovalSubmission(
				decision="REJECT",
				operator_id="operator-01",
				reason="Rejected during review.",
			),
		)

		result = self.evaluate(command_id)

		self.assertEqual(result.status, "BLOCKED")
		self.assertEqual(result.reason_code, "APPROVAL_REJECTED")

	def test_pending_command_is_never_execution_eligible(self) -> None:
		command_id = self.create_command()

		result = self.evaluate(command_id)

		self.assertEqual(result.status, "BLOCKED")
		self.assertEqual(result.reason_code, "APPROVAL_PENDING")

	def test_expired_review_command_is_blocked_with_approval_expired(self) -> None:
		command_id = self.create_command()
		expired_at = (self.EVALUATION_TIME - timedelta(seconds=1)).isoformat()
		connection = get_connection()
		try:
			connection.execute(
				"UPDATE command_metadata SET expires_at = ? WHERE command_id = ?",
				(expired_at, str(command_id)),
			)
			connection.commit()
		finally:
			connection.close()

		result = self.evaluate(command_id)

		self.assertEqual(result.status, "BLOCKED")
		self.assertEqual(result.reason_code, "APPROVAL_EXPIRED")

	def test_missing_device_state_fails_closed_and_is_audited(self) -> None:
		command_id = self.create_command()
		self.approve_command(command_id)
		result = self.evaluate(command_id)

		self.assertEqual(result.status, "BLOCKED")
		self.assertEqual(result.reason_code, "SAFETY_GATE_DEVICE_STATE_MISSING")
		self.assertEqual(
			get_events_for_command(command_id)[-1].reason_code,
			"SAFETY_GATE_DEVICE_STATE_MISSING",
		)

	def test_allow_command_still_fails_closed_on_missing_or_unsafe_state(self) -> None:
		missing_state_id = self.create_command(action="inspect")
		missing_result = self.evaluate(missing_state_id)

		unsafe_state_id = self.create_command(action="inspect")
		self.record_state(self.make_state(connected=False))
		unsafe_result = self.evaluate(unsafe_state_id)

		self.assertEqual(missing_result.status, "BLOCKED")
		self.assertEqual(
			missing_result.reason_code,
			"SAFETY_GATE_DEVICE_STATE_MISSING",
		)
		self.assertEqual(unsafe_result.status, "BLOCKED")
		self.assertEqual(
			unsafe_result.reason_code,
			"SAFETY_GATE_DEVICE_DISCONNECTED",
		)

	def test_allow_command_with_approval_record_is_rejected(self) -> None:
		command_id = self.create_command(action="inspect")
		connection = get_connection()
		try:
			connection.execute(
				"""
				INSERT INTO approvals (
					command_id, decision, operator_id, decided_at, reason
				) VALUES (?, 'APPROVE', 'operator-01', ?, 'Inconsistent test state.')
				""",
				(str(command_id), self.EVALUATION_TIME.isoformat()),
			)
			connection.commit()
		finally:
			connection.close()

		result = self.evaluate(command_id)

		self.assertEqual(result.status, "BLOCKED")
		self.assertEqual(result.reason_code, "COMMAND_NOT_APPROVED")

	def test_missing_safety_configuration_fails_closed_and_is_audited(self) -> None:
		command_id = self.create_command()
		self.approve_command(command_id)
		self.save_state(self.make_state())
		result = evaluate_execution_eligibility(
			command_id,
			None,
			now=self.EVALUATION_TIME,
		)

		self.assertEqual(result.status, "BLOCKED")
		self.assertEqual(
			result.reason_code,
			"SAFETY_GATE_SAFETY_CONFIGURATION_MISSING",
		)
		self.assertEqual(
			get_events_for_command(command_id)[-1].reason_code,
			"SAFETY_GATE_SAFETY_CONFIGURATION_MISSING",
		)

	def test_legacy_unverified_telemetry_blocks_execution_eligibility(self) -> None:
		command_id = self.create_command()
		self.approve_command(command_id)
		self.save_state(self.make_state(), provenance="LEGACY_UNVERIFIED")

		result = self.evaluate(command_id)

		self.assertEqual(result.status, "BLOCKED")
		self.assertEqual(
			result.reason_code,
			"SAFETY_GATE_UNVERIFIED_TELEMETRY_PROVENANCE",
		)
		self.assertIn("LEGACY_UNVERIFIED", result.reason)
		events = get_events_for_command(command_id)
		self.assertEqual(events[-1].event_type, "COMMAND_DECISION")
		self.assertEqual(events[-1].decision, "DENY")
		self.assertEqual(
			events[-1].reason_code,
			"SAFETY_GATE_UNVERIFIED_TELEMETRY_PROVENANCE",
		)

	def test_device_authenticated_telemetry_blocks_execution_eligibility(self) -> None:
		command_id = self.create_command()
		self.approve_command(command_id)
		self.save_state(self.make_state(), provenance="DEVICE_AUTHENTICATED")

		result = self.evaluate(command_id)

		self.assertEqual(result.status, "BLOCKED")
		self.assertEqual(
			result.reason_code,
			"SAFETY_GATE_UNVERIFIED_TELEMETRY_PROVENANCE",
		)
		self.assertIn("DEVICE_AUTHENTICATED", result.reason)

	def test_unknown_and_denied_commands_are_blocked(self) -> None:
		unknown_result = self.evaluate(uuid4())
		denied_command_id = self.create_command(action="unsupported")
		denied_result = self.evaluate(denied_command_id)

		self.assertEqual(unknown_result.status, "BLOCKED")
		self.assertEqual(unknown_result.reason_code, "COMMAND_NOT_FOUND")
		self.assertEqual(denied_result.status, "BLOCKED")
		self.assertEqual(denied_result.reason_code, "COMMAND_NOT_APPROVED")

	def test_approved_status_without_approval_record_is_blocked(self) -> None:
		command_id = self.create_command()
		connection = get_connection()
		try:
			connection.execute(
				"UPDATE commands SET status = 'APPROVED' WHERE command_id = ?",
				(str(command_id),),
			)
			connection.commit()
		finally:
			connection.close()

		result = self.evaluate(command_id)

		self.assertEqual(result.status, "BLOCKED")
		self.assertEqual(result.reason_code, "APPROVAL_RECORD_MISSING")

	def test_fsm_applies_consistently_to_motor_and_pump_including_control_actions(self) -> None:
		for target in ("motor-01", "pump-02"):
			self.record_state(self.make_state(device_id=target, motor_running=False))
			for action in ("start", "reset", "set", "configure", "enable", "disable"):
				with self.subTest(target=target, action=action, motor_running=False):
					command_id = register_command(
						CommandRequest(
							agent_id="agent-01",
							action=action,
							target=target,
							parameters={},
							requested_by="requester-01",
						)
					)
					self.approve_command(command_id)
					result = self.evaluate(command_id)
					self.assertEqual(result.status, "EXECUTION_ELIGIBLE")

			with self.subTest(target=target, action="stop", motor_running=False):
				stop_id = register_command(
					CommandRequest(
						agent_id="agent-01",
						action="stop",
						target=target,
						parameters={},
						requested_by="requester-01",
					)
				)
				self.approve_command(stop_id)
				blocked = self.evaluate(stop_id)
				self.assertEqual(blocked.status, "BLOCKED")
				self.assertEqual(blocked.reason_code, "FSM_INVALID_TRANSITION")


if __name__ == "__main__":
	unittest.main()
