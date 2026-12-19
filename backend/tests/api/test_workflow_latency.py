import asyncio
import json
import os
import sqlite3
import tempfile
import time
import unittest
from pathlib import Path
from typing import Any
from unittest.mock import patch

from app.core.config import get_gateway_settings, get_settings
from app.db.session import get_connection
from app.main import app
from app.repositories.operator_device_repository import assign_device_to_operator
from tests.api.auth_helpers import (
	create_test_operator,
	start_test_authentication,
	stop_test_authentication,
)


class SimulatedWorkflowAndLatencyTests(unittest.TestCase):
	def setUp(self) -> None:
		self._temporary_directory = tempfile.TemporaryDirectory()
		self._database_environment = patch.dict(
			os.environ,
			{
				"AEGIS_DATABASE_PATH": str(
					Path(self._temporary_directory.name) / "workflow_latency.sqlite3"
				),
				"AEGIS_SAFETY_MINIMUM_OPERATING_TEMPERATURE_C": "0",
				"AEGIS_SAFETY_MAXIMUM_OPERATING_TEMPERATURE_C": "85",
				"AEGIS_SAFETY_MAXIMUM_STATE_AGE_SECONDS": "300",
				"AEGIS_GATEWAY_MODE": "simulated",
			},
		)
		self._database_environment.start()
		get_settings.cache_clear()
		get_gateway_settings.cache_clear()
		self._auth_environment = start_test_authentication()
		self.token, self.operator_id = create_test_operator(
			"workflow-operator",
			("requester", "approver", "simulator", "auditor"),
		)
		assign_device_to_operator(self.operator_id, "motor-01")
		assign_device_to_operator(self.operator_id, "pump-02")

	def tearDown(self) -> None:
		get_settings.cache_clear()
		get_gateway_settings.cache_clear()
		stop_test_authentication(self._auth_environment)
		self._database_environment.stop()
		self._temporary_directory.cleanup()

	def request(
		self,
		method: str,
		path: str,
		payload: dict[str, object] | None = None,
	) -> tuple[int, Any, float]:
		headers = [
			(b"content-type", b"application/json"),
			(b"authorization", f"Bearer {self.token}".encode("ascii")),
		]
		raw_path, _, query = path.partition("?")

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
				"path": raw_path,
				"raw_path": raw_path.encode("ascii"),
				"query_string": query.encode("ascii"),
				"headers": headers,
				"server": ("testserver", 80),
				"client": ("testclient", 12345),
				"root_path": "",
			}
			await app(scope, receive, send)
			return messages

		started = time.perf_counter()
		messages = asyncio.run(send_request())
		elapsed_ms = (time.perf_counter() - started) * 1000.0
		response_start = next(
			message for message in messages if message["type"] == "http.response.start"
		)
		response_body = b"".join(
			message.get("body", b"")
			for message in messages
			if message["type"] == "http.response.body"
		)
		return response_start["status"], json.loads(response_body), elapsed_ms

	def test_end_to_end_simulated_lifecycle_and_append_only_audit_trail(self) -> None:
		# Reset both virtual devices to nominal safe telemetry
		for device_id in ("motor-01", "pump-02"):
			status_code, state, _ = self.request(
				"POST",
				f"/api/v1/devices/{device_id}/simulate-fault",
				{"preset": "nominal"},
			)
			self.assertEqual(status_code, 200)
			self.assertFalse(state["motor_running"])

		# 1. Read-only ALLOW command -> simulate + execute without approval
		inspect_status, inspect_cmd, _ = self.request(
			"POST",
			"/api/v1/commands",
			{
				"agent_id": "agent-telemetry",
				"action": "inspect",
				"target": "motor-01",
				"parameters": {"sample_rate_hz": 5},
				"requested_by": "op",
			},
		)
		self.assertEqual(inspect_status, 202)
		self.assertEqual(inspect_cmd["decision"], "ALLOW")
		sim_status, sim_body, _ = self.request(
			"POST", f"/api/v1/commands/{inspect_cmd['command_id']}/simulate"
		)
		self.assertEqual(sim_status, 200)
		self.assertEqual(sim_body["result"]["physical_command_sent"], "false")

		# 2. Unsupported DENY command -> blocked and audited
		deny_status, deny_cmd, _ = self.request(
			"POST",
			"/api/v1/commands",
			{
				"agent_id": "rogue-agent",
				"action": "override_power_grid",
				"target": "motor-01",
				"parameters": {"disable_safeties": True},
				"requested_by": "op",
			},
		)
		self.assertEqual(deny_status, 202)
		self.assertEqual(deny_cmd["decision"], "DENY")

		# 3. State-changing REVIEW -> APPROVE -> Simulate -> Execute -> Set -> Stop -> Reset
		_, start_cmd, _ = self.request(
			"POST",
			"/api/v1/commands",
			{
				"agent_id": "agent-motion",
				"action": "start",
				"target": "pump-02",
				"parameters": {"target_rpm": 1400},
				"requested_by": "op",
			},
		)
		start_id = start_cmd["command_id"]
		self.assertEqual(start_cmd["decision"], "REVIEW")
		app_status, _, _ = self.request(
			"POST",
			f"/api/v1/approvals/{start_id}",
			{"decision": "APPROVE", "operator_id": "op", "reason": "Perimeter clear."},
		)
		self.assertEqual(app_status, 201)
		sim_start_status, _, _ = self.request(
			"POST", f"/api/v1/commands/{start_id}/simulate"
		)
		self.assertEqual(sim_start_status, 200)
		exec_start_status, exec_start_body, _ = self.request(
			"POST", f"/api/v1/commands/{start_id}/execute"
		)
		self.assertEqual(exec_start_status, 200)
		self.assertTrue(exec_start_body["device_state"]["motor_running"])

		audit_status, events, _ = self.request("GET", f"/api/v1/audit/{start_id}")
		self.assertEqual(audit_status, 200)
		self.assertEqual(
			[evt["event_type"] for evt in events],
			[
				"COMMAND_RECEIVED",
				"COMMAND_DECISION",
				"APPROVAL_GRANTED",
				"COMMAND_DECISION",
				"SIMULATION_COMPLETED",
				"COMMAND_DECISION",
				"EXECUTION_SUCCEEDED",
			],
		)

		# Approved control action (`set`) works while pump-02 is running
		_, set_cmd, _ = self.request(
			"POST",
			"/api/v1/commands",
			{
				"agent_id": "agent-thermal",
				"action": "set",
				"target": "pump-02",
				"parameters": {"thermal_cutoff_c": 80.0},
				"requested_by": "op",
			},
		)
		self.request(
			"POST",
			f"/api/v1/approvals/{set_cmd['command_id']}",
			{"decision": "APPROVE", "operator_id": "op", "reason": "Lower thermal limit."},
		)
		exec_set_status, _, _ = self.request(
			"POST", f"/api/v1/commands/{set_cmd['command_id']}/execute"
		)
		self.assertEqual(exec_set_status, 200)

		# Verify append-only immutability remains enforced after execution events
		connection = get_connection()
		try:
			with self.assertRaises(sqlite3.IntegrityError):
				connection.execute("DELETE FROM audit_events")
			with self.assertRaises(sqlite3.IntegrityError):
				connection.execute("UPDATE audit_events SET reason = 'tampered'")
		finally:
			connection.close()

	def test_workflow_endpoints_meet_latency_budget(self) -> None:
		self.request(
			"POST",
			"/api/v1/devices/motor-01/simulate-fault",
			{"preset": "nominal"},
		)

		latencies_ms: list[float] = []
		for _ in range(5):
			status_create, cmd, create_ms = self.request(
				"POST",
				"/api/v1/commands",
				{
					"agent_id": "agent-latency",
					"action": "start",
					"target": "motor-01",
					"parameters": {"target_rpm": 1200},
					"requested_by": "op",
				},
			)
			self.assertEqual(status_create, 202)
			latencies_ms.append(create_ms)
			cmd_id = cmd["command_id"]

			status_app, _, app_ms = self.request(
				"POST",
				f"/api/v1/approvals/{cmd_id}",
				{"decision": "APPROVE", "operator_id": "op", "reason": "Latency check."},
			)
			self.assertEqual(status_app, 201)
			latencies_ms.append(app_ms)

			status_sim, _, sim_ms = self.request(
				"POST", f"/api/v1/commands/{cmd_id}/simulate"
			)
			self.assertEqual(status_sim, 200)
			latencies_ms.append(sim_ms)

			status_audit, _, audit_ms = self.request("GET", f"/api/v1/audit/{cmd_id}")
			self.assertEqual(status_audit, 200)
			latencies_ms.append(audit_ms)

		max_latency_ms = max(latencies_ms)
		avg_latency_ms = sum(latencies_ms) / len(latencies_ms)
		self.assertGreater(avg_latency_ms, 0.0)
		self.assertLess(max_latency_ms, 500.0)
		self.assertLess(avg_latency_ms, 200.0)


if __name__ == "__main__":
	unittest.main()
