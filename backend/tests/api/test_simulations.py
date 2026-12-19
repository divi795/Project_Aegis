import asyncio
import json
import os
import sqlite3
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from unittest.mock import patch
from uuid import UUID, uuid4

from app.core.config import get_settings
from app.db.session import get_connection
from app.main import app
from app.models.audit_event import AuditEventRecord
from app.models.simulation import SimulationRecord
from app.repositories.audit_repository import append_events, get_events_for_command
from app.repositories.operator_device_repository import assign_device_to_operator
from app.repositories.simulation_repository import get_simulation
from app.repositories.simulation_repository import (
	SimulationRepositoryError,
	save_simulation,
)
from app.services.audit_service import build_simulation_event
from tests.api.auth_helpers import (
	create_test_operator,
	start_test_authentication,
	stop_test_authentication,
)


class SimulationApiTests(unittest.TestCase):
	def setUp(self) -> None:
		self._temporary_directory = tempfile.TemporaryDirectory()
		self.database_path = Path(self._temporary_directory.name) / "simulations.sqlite3"
		self._database_environment = patch.dict(
			os.environ,
			{"AEGIS_DATABASE_PATH": str(self.database_path)},
		)
		self._safety_environment = patch.dict(
			os.environ,
			{
				"AEGIS_SAFETY_MINIMUM_OPERATING_TEMPERATURE_C": "0",
				"AEGIS_SAFETY_MAXIMUM_OPERATING_TEMPERATURE_C": "100",
				"AEGIS_SAFETY_MAXIMUM_STATE_AGE_SECONDS": "3600",
			},
		)
		self._database_environment.start()
		self._safety_environment.start()
		self._auth_environment = start_test_authentication()
		self.token, self.operator_id = create_test_operator(
			"simulation-test-operator",
			("requester", "approver", "simulator", "auditor"),
		)
		get_settings.cache_clear()

	def tearDown(self) -> None:
		get_settings.cache_clear()
		stop_test_authentication(self._auth_environment)
		self._safety_environment.stop()
		self._database_environment.stop()
		self._temporary_directory.cleanup()

	def request(
		self,
		method: str,
		path: str,
		payload: dict[str, object] | None = None,
	) -> tuple[int, Any]:
		async def send_request() -> list[dict[str, object]]:
			messages: list[dict[str, object]] = []
			request_sent = False

			async def receive() -> dict[str, object]:
				nonlocal request_sent
				if request_sent:
					return {"type": "http.disconnect"}
				request_sent = True
				body = b"" if payload is None else json.dumps(payload).encode("utf-8")
				return {"type": "http.request", "body": body, "more_body": False}

			async def send(message: dict[str, object]) -> None:
				messages.append(message)

			scope: dict[str, object] = {
				"type": "http",
				"asgi": {"version": "3.0", "spec_version": "2.3"},
				"http_version": "1.1",
				"method": method,
				"scheme": "http",
				"path": path,
				"raw_path": path.encode("ascii"),
				"query_string": b"",
				"headers": [
					(b"content-type", b"application/json"),
					(b"authorization", f"Bearer {self.token}".encode("ascii")),
				],
				"server": ("testserver", 80),
				"client": ("testclient", 12345),
				"root_path": "",
			}
			await app(scope, receive, send)
			return messages

		messages = asyncio.run(send_request())
		response_start = next(
			message for message in messages if message["type"] == "http.response.start"
		)
		response_body = b"".join(
			message.get("body", b"")
			for message in messages
			if message["type"] == "http.response.body"
		)
		return response_start["status"], json.loads(response_body)

	def create_command(
		self,
		action: str = "start",
		*,
		target: str | None = None,
	) -> tuple[str, str]:
		target = target or f"device-{uuid4().hex}"
		assign_device_to_operator(self.operator_id, target)
		status_code, response = self.request(
			"POST",
			"/api/v1/commands",
			{
				"agent_id": "agent-01",
				"action": action,
				"target": target,
				"parameters": {},
				"requested_by": "requester-01",
			},
		)
		self.assertEqual(status_code, 202)
		return response["command_id"], target

	def approve_command(self, command_id: str, decision: str = "APPROVE") -> None:
		status_code, _ = self.request(
			"POST",
			f"/api/v1/approvals/{command_id}",
			{
				"decision": decision,
				"operator_id": "operator-01",
				"reason": "Reviewed for simulation test.",
			},
		)
		self.assertEqual(status_code, 201)

	def post_state(
		self,
		target: str,
		*,
		connected: bool = True,
		temperature: float = 50.0,
		motor_running: bool = False,
		emergency_stop: bool = False,
		timestamp: datetime | None = None,
	) -> None:
		status_code, _ = self.request(
			"POST",
			f"/api/v1/devices/{target}/state",
			{
				"device_id": target,
				"connected": connected,
				"temperature": temperature,
				"motor_running": motor_running,
				"emergency_stop": emergency_stop,
				"timestamp": (timestamp or datetime.now(timezone.utc)).isoformat(),
			},
		)
		self.assertEqual(status_code, 200)

	def test_approved_safe_command_is_simulated_and_audited(self) -> None:
		command_id, target = self.create_command()
		self.approve_command(command_id)
		self.post_state(target)

		status_code, response = self.request(
			"POST", f"/api/v1/commands/{command_id}/simulate"
		)

		self.assertEqual(status_code, 200)
		self.assertEqual(response["status"], "SIMULATED")
		self.assertEqual(response["result"]["action"], "start")
		self.assertEqual(response["result"]["target"], target)
		self.assertEqual(response["result"]["physical_command_sent"], "false")
		events = get_events_for_command(UUID(command_id))
		self.assertEqual(events[-1].event_type, "SIMULATION_COMPLETED")
		self.assertEqual(events[-1].reason_code, "SIMULATION_COMPLETED")

	def test_allow_inspect_command_simulates_without_approval(self) -> None:
		command_id, target = self.create_command(action="inspect")
		self.post_state(target)

		status_code, response = self.request(
			"POST", f"/api/v1/commands/{command_id}/simulate"
		)

		self.assertEqual(status_code, 200)
		self.assertEqual(response["status"], "SIMULATED")
		self.assertEqual(response["result"]["physical_command_sent"], "false")
		self.assertIsNotNone(get_simulation(UUID(command_id)))
		connection = get_connection()
		try:
			approval = connection.execute(
				"SELECT 1 FROM approvals WHERE command_id = ?",
				(command_id,),
			).fetchone()
		finally:
			connection.close()
		self.assertIsNone(approval)
		events = get_events_for_command(UUID(command_id))
		self.assertEqual(events[-1].event_type, "SIMULATION_COMPLETED")

	def test_allow_inspect_still_blocks_missing_or_unsafe_device_state(self) -> None:
		missing_id, _ = self.create_command(action="inspect")
		missing_status, missing_response = self.request(
			"POST", f"/api/v1/commands/{missing_id}/simulate"
		)

		unsafe_id, unsafe_target = self.create_command(action="inspect")
		self.post_state(unsafe_target, connected=False)
		unsafe_status, unsafe_response = self.request(
			"POST", f"/api/v1/commands/{unsafe_id}/simulate"
		)

		self.assertEqual(missing_status, 409)
		self.assertEqual(
			missing_response["detail"]["code"],
			"SAFETY_GATE_DEVICE_STATE_MISSING",
		)
		self.assertEqual(unsafe_status, 409)
		self.assertEqual(
			unsafe_response["detail"]["code"],
			"SAFETY_GATE_DEVICE_DISCONNECTED",
		)
		self.assertIsNone(get_simulation(UUID(missing_id)))
		self.assertIsNone(get_simulation(UUID(unsafe_id)))

	def test_simulation_repository_rejects_inconsistent_status_approval_pairs(self) -> None:
		allow_id, _ = self.create_command(action="inspect")
		approved_id, _ = self.create_command()
		denied_id, _ = self.create_command(action="unsupported")
		connection = get_connection()
		try:
			connection.execute(
				"""
				INSERT INTO approvals (
					command_id, decision, operator_id, decided_at, reason
				) VALUES (?, 'APPROVE', 'operator-01', ?, 'Inconsistent test state.')
				""",
				(allow_id, datetime.now(timezone.utc).isoformat()),
			)
			connection.execute(
				"UPDATE commands SET status = 'APPROVED' WHERE command_id = ?",
				(approved_id,),
			)
			connection.commit()
		finally:
			connection.close()

		for command_id in (allow_id, approved_id, denied_id):
			with self.subTest(command_id=command_id):
				simulation = SimulationRecord(
					command_id=UUID(command_id),
					status="SIMULATED",
					result={"physical_command_sent": "false"},
					simulated_at=datetime.now(timezone.utc),
				)
				with self.assertRaises(SimulationRepositoryError) as error:
					save_simulation(simulation, build_simulation_event(simulation))
				self.assertEqual(error.exception.code, "COMMAND_NOT_APPROVED")

	def test_motor_start_and_stop_require_updated_reported_state(self) -> None:
		initial_timestamp = datetime.now(timezone.utc) - timedelta(seconds=10)
		start_id, target = self.create_command(target="motor-01")
		self.approve_command(start_id)
		self.post_state(target, timestamp=initial_timestamp)

		start_status, _ = self.request(
			"POST", f"/api/v1/commands/{start_id}/simulate"
		)

		self.assertEqual(start_status, 200)
		start_events = get_events_for_command(UUID(start_id))
		self.assertEqual(start_events[-2].decision, "ALLOW")
		self.assertEqual(start_events[-2].reason_code, "FSM_TRANSITION_ALLOWED")

		stop_id, _ = self.create_command("stop", target="motor-01")
		self.approve_command(stop_id)
		self.post_state(target, timestamp=initial_timestamp + timedelta(seconds=1))
		blocked_status, blocked_response = self.request(
			"POST", f"/api/v1/commands/{stop_id}/simulate"
		)

		self.assertEqual(blocked_status, 409)
		self.assertEqual(
			blocked_response["detail"]["code"],
			"FSM_INVALID_TRANSITION",
		)
		self.assertIsNone(get_simulation(UUID(stop_id)))
		blocked_event = get_events_for_command(UUID(stop_id))[-1]
		self.assertEqual(blocked_event.decision, "DENY")
		self.assertEqual(blocked_event.reason_code, "FSM_INVALID_TRANSITION")

		self.post_state(
			target,
			motor_running=True,
			timestamp=initial_timestamp + timedelta(seconds=2),
		)
		stop_status, _ = self.request(
			"POST", f"/api/v1/commands/{stop_id}/simulate"
		)

		self.assertEqual(stop_status, 200)
		stop_events = get_events_for_command(UUID(stop_id))
		self.assertEqual(stop_events[-2].decision, "ALLOW")
		self.assertEqual(stop_events[-2].reason_code, "FSM_TRANSITION_ALLOWED")

	def test_motor_invalid_transitions_are_blocked_and_control_actions_allowed(self) -> None:
		base_timestamp = datetime.now(timezone.utc) - timedelta(seconds=100)
		offset = 0
		for target in ("motor-01", "pump-02"):
			for action, motor_running, expected_code in (
				("start", True, "FSM_INVALID_TRANSITION"),
				("stop", False, "FSM_INVALID_TRANSITION"),
			):
				with self.subTest(target=target, action=action, motor_running=motor_running):
					command_id, _ = self.create_command(action, target=target)
					self.approve_command(command_id)
					self.post_state(
						target,
						motor_running=motor_running,
						timestamp=base_timestamp + timedelta(seconds=offset),
					)
					offset += 1

					status_code, response = self.request(
						"POST", f"/api/v1/commands/{command_id}/simulate"
					)

					self.assertEqual(status_code, 409)
					self.assertEqual(response["detail"]["code"], expected_code)
					self.assertIsNone(get_simulation(UUID(command_id)))
					event = get_events_for_command(UUID(command_id))[-1]
					self.assertEqual(event.event_type, "COMMAND_DECISION")
					self.assertEqual(event.decision, "DENY")
					self.assertEqual(event.reason_code, expected_code)

			for action in ("reset", "set", "configure", "enable", "disable"):
				with self.subTest(target=target, action=action, motor_running=False):
					command_id, _ = self.create_command(action, target=target)
					self.approve_command(command_id)
					self.post_state(
						target,
						motor_running=False,
						timestamp=base_timestamp + timedelta(seconds=offset),
					)
					offset += 1

					status_code, response = self.request(
						"POST", f"/api/v1/commands/{command_id}/simulate"
					)

					self.assertEqual(status_code, 200)
					self.assertEqual(response["status"], "SIMULATED")
					events = get_events_for_command(UUID(command_id))
					self.assertEqual(events[-2].decision, "ALLOW")
					self.assertEqual(events[-2].reason_code, "FSM_TRANSITION_ALLOWED")
					self.assertEqual(events[-1].event_type, "SIMULATION_COMPLETED")

	def test_pending_rejected_denied_and_unknown_commands_are_blocked(self) -> None:
		pending_id, pending_target = self.create_command()
		self.post_state(pending_target)
		rejected_id, rejected_target = self.create_command()
		self.approve_command(rejected_id, decision="REJECT")
		self.post_state(rejected_target)
		denied_id, denied_target = self.create_command(action="unsupported")
		self.post_state(denied_target)
		unknown_id = str(uuid4())

		for command_id, expected_code in (
			(pending_id, "APPROVAL_PENDING"),
			(rejected_id, "APPROVAL_REJECTED"),
			(denied_id, "COMMAND_NOT_APPROVED"),
		):
			with self.subTest(command_id=command_id):
				status_code, response = self.request(
					"POST", f"/api/v1/commands/{command_id}/simulate"
				)
				self.assertEqual(status_code, 409)
				self.assertEqual(response["detail"]["code"], expected_code)
				self.assertIsNone(get_simulation(UUID(command_id)))

		unknown_status, unknown_response = self.request(
			"POST", f"/api/v1/commands/{unknown_id}/simulate"
		)
		self.assertEqual(unknown_status, 404)
		self.assertEqual(unknown_response["detail"]["code"], "COMMAND_NOT_FOUND")

	def test_safety_failures_block_simulation_and_record_deny_events(self) -> None:
		failure_states = (
			{"connected": False},
			{"emergency_stop": True},
			{"temperature": 101.0},
			{
				"timestamp": datetime.now(timezone.utc) - timedelta(seconds=7200),
			},
		)
		for state_fields in failure_states:
			with self.subTest(state_fields=state_fields):
				command_id, target = self.create_command()
				self.approve_command(command_id)
				self.post_state(target, **state_fields)

				status_code, response = self.request(
					"POST", f"/api/v1/commands/{command_id}/simulate"
				)

				self.assertEqual(status_code, 409)
				self.assertTrue(response["detail"]["code"].startswith("SAFETY_GATE_"))
				events = get_events_for_command(UUID(command_id))
				self.assertEqual(events[-1].event_type, "COMMAND_DECISION")
				self.assertEqual(events[-1].decision, "DENY")

	def test_duplicate_simulation_request_is_rejected_without_duplicate_audit(self) -> None:
		command_id, target = self.create_command()
		self.approve_command(command_id)
		self.post_state(target)
		path = f"/api/v1/commands/{command_id}/simulate"
		first_status, first_response = self.request("POST", path)
		second_status, second_response = self.request("POST", path)

		self.assertEqual(first_status, 200)
		self.assertEqual(first_response["status"], "SIMULATED")
		self.assertEqual(second_status, 409)
		self.assertEqual(
			second_response["detail"]["code"],
			"SIMULATION_ALREADY_EXISTS",
		)
		events = get_events_for_command(UUID(command_id))
		self.assertEqual(
			sum(event.event_type == "SIMULATION_COMPLETED" for event in events),
			1,
		)

	def test_simulation_blocked_on_legacy_unverified_telemetry(self) -> None:
		command_id, target = self.create_command()
		self.approve_command(command_id)

		con = get_connection()
		try:
			con.execute(
				"""
				INSERT INTO device_states (
					device_id, connected, temperature, motor_running, emergency_stop, timestamp,
					provenance, reporter_operator_id
				) VALUES (?, 1, 45.0, 0, 0, ?, 'LEGACY_UNVERIFIED', NULL)
				""",
				(target, datetime.now(timezone.utc).isoformat()),
			)
			con.commit()
		finally:
			con.close()

		status_code, response = self.request(
			"POST",
			f"/api/v1/commands/{command_id}/simulate",
		)
		self.assertEqual(status_code, 409)
		self.assertEqual(
			response["detail"]["code"],
			"SAFETY_GATE_UNVERIFIED_TELEMETRY_PROVENANCE",
		)

		events = get_events_for_command(UUID(command_id))
		self.assertEqual(events[-1].decision, "DENY")
		self.assertEqual(
			events[-1].reason_code,
			"SAFETY_GATE_UNVERIFIED_TELEMETRY_PROVENANCE",
		)

	def test_simulation_blocked_on_device_authenticated_telemetry(self) -> None:
		command_id, target = self.create_command()
		self.approve_command(command_id)

		con = get_connection()
		try:
			con.execute(
				"""
				INSERT INTO device_states (
					device_id, connected, temperature, motor_running, emergency_stop, timestamp,
					provenance, reporter_operator_id
				) VALUES (?, 1, 45.0, 0, 0, ?, 'DEVICE_AUTHENTICATED', NULL)
				""",
				(target, datetime.now(timezone.utc).isoformat()),
			)
			con.commit()
		finally:
			con.close()

		status_code, response = self.request(
			"POST",
			f"/api/v1/commands/{command_id}/simulate",
		)
		self.assertEqual(status_code, 409)
		self.assertEqual(
			response["detail"]["code"],
			"SAFETY_GATE_UNVERIFIED_TELEMETRY_PROVENANCE",
		)

	def test_legacy_audit_events_are_preserved_by_schema_migration(self) -> None:
		self._database_environment.stop()
		self.database_path = Path(self._temporary_directory.name) / "legacy.sqlite3"
		self._database_environment = patch.dict(
			os.environ,
			{"AEGIS_DATABASE_PATH": str(self.database_path)},
		)
		self._database_environment.start()
		connection = sqlite3.connect(self.database_path)
		connection.executescript(
			"""
			CREATE TABLE commands (
				command_id TEXT PRIMARY KEY,
				status TEXT NOT NULL CHECK (
					status IN ('ALLOW', 'DENY', 'REVIEW', 'APPROVED', 'REJECTED')
				),
				action TEXT NOT NULL,
				target TEXT NOT NULL
			);
			CREATE TABLE audit_events (
				event_id TEXT PRIMARY KEY,
				command_id TEXT NOT NULL REFERENCES commands(command_id),
				event_type TEXT NOT NULL CHECK (
					event_type IN (
						'COMMAND_RECEIVED', 'COMMAND_DECISION',
						'APPROVAL_GRANTED', 'APPROVAL_REJECTED'
					)
				),
				event_timestamp TEXT NOT NULL,
				actor_id TEXT,
				decision TEXT,
				reason_code TEXT,
				reason TEXT
			);
			INSERT INTO commands VALUES (
				'00000000-0000-0000-0000-000000000001', 'APPROVED', 'start', 'device-01'
			);
			INSERT INTO audit_events VALUES (
				'00000000-0000-0000-0000-000000000002',
				'00000000-0000-0000-0000-000000000001',
				'COMMAND_RECEIVED', '2026-11-11T12:00:00+00:00',
				'requester-01', NULL, NULL, NULL
			);
			"""
		)
		connection.commit()
		connection.close()

		connection = get_connection()
		connection.close()
		command_id = UUID("00000000-0000-0000-0000-000000000001")
		append_events(
			[
				AuditEventRecord(
					event_id=UUID("00000000-0000-0000-0000-000000000003"),
					command_id=command_id,
					event_type="SIMULATION_COMPLETED",
					timestamp=datetime(2026, 11, 11, 12, 0, 1, tzinfo=timezone.utc),
					reason_code="SIMULATION_COMPLETED",
					reason="Simulation migration test.",
				)
			]
		)

		events = get_events_for_command(command_id)
		self.assertEqual(
			[event.event_type for event in events],
			["COMMAND_RECEIVED", "SIMULATION_COMPLETED"],
		)


if __name__ == "__main__":
	unittest.main()
