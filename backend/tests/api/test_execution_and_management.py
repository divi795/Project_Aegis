import asyncio
import json
import os
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest.mock import patch
from uuid import uuid4

import httpx

from app.cli.nodemcu_simulator import create_simulator_app
from app.core.config import get_gateway_settings, get_settings
from app.core.logging import JsonLogFormatter
from app.integrations.device_gateway import (
	get_simulated_gateway,
	sync_simulated_gateway_from_db,
)
from app.integrations.nodemcu.client import NodeMcuClientError, NodeMcuHttpClient
from app.integrations.nodemcu.schemas import NodeMcuActuationRequest
from app.main import app
from app.repositories.operator_device_repository import assign_device_to_operator
from tests.api.auth_helpers import (
	create_test_operator,
	start_test_authentication,
	stop_test_authentication,
)


class ExecutionAndManagementApiTests(unittest.TestCase):
	def setUp(self) -> None:
		self._temporary_directory = tempfile.TemporaryDirectory()
		self._database_environment = patch.dict(
			os.environ,
			{
				"AEGIS_DATABASE_PATH": str(
					Path(self._temporary_directory.name) / "exec_mgmt.sqlite3"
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
			"full-operator",
			("requester", "approver", "simulator", "auditor", "operator_admin"),
		)
		assign_device_to_operator(self.operator_id, "motor-01")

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
		*,
		token: str | None = None,
	) -> tuple[int, Any]:
		active_token = self.token if token is None else token
		headers = [(b"content-type", b"application/json")]
		if active_token:
			headers.append((b"authorization", f"Bearer {active_token}".encode("ascii")))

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

	def test_command_create_returns_decision_and_lists_persist(self) -> None:
		status_code, created = self.request(
			"POST",
			"/api/v1/commands",
			{
				"agent_id": "agent-planner",
				"action": "start",
				"target": "motor-01",
				"parameters": {"target_rpm": 1450},
				"requested_by": "ignored",
			},
		)
		self.assertEqual(status_code, 202)
		self.assertEqual(created["decision"], "REVIEW")
		self.assertEqual(created["reason_code"], "STATE_CHANGE_REQUIRES_REVIEW")

		list_status, commands = self.request("GET", "/api/v1/commands?status=REVIEW")
		self.assertEqual(list_status, 200)
		self.assertEqual(len(commands), 1)
		self.assertEqual(commands[0]["command_id"], created["command_id"])
		self.assertEqual(commands[0]["parameters"], {"target_rpm": 1450})

		detail_status, detail = self.request(
			"GET", f"/api/v1/commands/{created['command_id']}"
		)
		self.assertEqual(detail_status, 200)
		self.assertEqual(detail["agent_id"], "agent-planner")

	def test_fault_simulation_and_simulated_execution_update_motor_state(self) -> None:
		fault_status, state = self.request(
			"POST",
			"/api/v1/devices/motor-01/simulate-fault",
			{"preset": "nominal"},
		)
		self.assertEqual(fault_status, 200)
		self.assertFalse(state["motor_running"])

		_, cmd = self.request(
			"POST",
			"/api/v1/commands",
			{
				"agent_id": "agent-planner",
				"action": "start",
				"target": "motor-01",
				"parameters": {"target_rpm": 1500},
				"requested_by": "op",
			},
		)
		command_id = cmd["command_id"]
		self.request(
			"POST",
			f"/api/v1/approvals/{command_id}",
			{"decision": "APPROVE", "operator_id": "op", "reason": "Safe to start."},
		)

		exec_status, exec_body = self.request(
			"POST", f"/api/v1/commands/{command_id}/execute"
		)
		self.assertEqual(exec_status, 200)
		self.assertEqual(exec_body["status"], "EXECUTED")
		self.assertEqual(exec_body["gateway_mode"], "simulated")
		self.assertTrue(exec_body["device_state"]["motor_running"])

		dup_status, dup_body = self.request(
			"POST", f"/api/v1/commands/{command_id}/execute"
		)
		self.assertEqual(dup_status, 409)
		self.assertEqual(dup_body["detail"]["code"], "EXECUTION_ALREADY_EXISTS")

		# Inject overheat fault and confirm next stop command is blocked by safety gate
		overheat_status, overheat_state = self.request(
			"POST",
			"/api/v1/devices/motor-01/simulate-fault",
			{"preset": "overheat"},
		)
		self.assertEqual(overheat_status, 200)
		self.assertGreater(overheat_state["temperature"], 85.0)

		_, stop_cmd = self.request(
			"POST",
			"/api/v1/commands",
			{
				"agent_id": "agent-planner",
				"action": "stop",
				"target": "motor-01",
				"parameters": {},
				"requested_by": "op",
			},
		)
		self.request(
			"POST",
			f"/api/v1/approvals/{stop_cmd['command_id']}",
			{"decision": "APPROVE", "operator_id": "op", "reason": "Try stop."},
		)
		blocked_status, blocked_body = self.request(
			"POST", f"/api/v1/commands/{stop_cmd['command_id']}/execute"
		)
		self.assertEqual(blocked_status, 409)
		self.assertEqual(
			blocked_body["detail"]["code"],
			"SAFETY_GATE_OPERATING_TEMPERATURE_OUT_OF_RANGE",
		)

		audit_status, audit_events = self.request("GET", "/api/v1/audit?limit=50")
		self.assertEqual(audit_status, 200)
		self.assertTrue(
			any(
				evt["event_type"] == "EXECUTION_SUCCEEDED"
				and evt["reason_code"] == "EXECUTION_COMPLETED"
				for evt in audit_events
			)
		)

	def test_operator_management_endpoints_and_device_list(self) -> None:
		create_status, created = self.request(
			"POST",
			"/api/v1/operators",
			{
				"username": "new-sim-user",
				"password": "StrongPassword123",
				"roles": ["simulator"],
			},
		)
		self.assertEqual(create_status, 201)
		self.assertEqual(created["username"], "new-sim-user")

		assign_status, assigned = self.request(
			"POST",
			f"/api/v1/operators/{created['operator_id']}/devices",
			{"device_id": "pump-02"},
		)
		self.assertEqual(assign_status, 200)
		self.assertIn("pump-02", assigned["assigned_devices"])

		list_status, devices = self.request("GET", "/api/v1/devices")
		self.assertEqual(list_status, 200)
		self.assertEqual([d["device_id"] for d in devices], ["motor-01"])

	def test_standalone_http_nodemcu_simulator_with_hmac(self) -> None:
		from datetime import datetime, timezone

		secret = "nodemcu-hmac-test-secret-32-chars!"
		sim_app = create_simulator_app(shared_secret=secret)

		def _asgi_sync_handler(request: httpx.Request) -> httpx.Response:
			async def _call() -> httpx.Response:
				async with httpx.AsyncClient(
					transport=httpx.ASGITransport(app=sim_app),
					base_url="http://nodemcu.local",
				) as async_client:
					resp = await async_client.request(
						request.method,
						str(request.url),
						headers=request.headers,
						content=request.content,
					)
					return httpx.Response(
						status_code=resp.status_code,
						headers=resp.headers,
						content=resp.content,
					)

			return asyncio.run(_call())

		transport = httpx.MockTransport(_asgi_sync_handler)

		authed_client = NodeMcuHttpClient(
			"http://nodemcu.local",
			shared_secret=secret,
			transport=transport,
		)
		health = authed_client.health()
		self.assertEqual(health.status, "online")

		res = authed_client.execute(
			NodeMcuActuationRequest(
				command_id=uuid4(),
				device_id="motor-01",
				action="start",
				parameters={"target_rpm": 1200},
				issued_at=datetime.now(timezone.utc),
			)
		)
		self.assertTrue(res.acknowledged)
		self.assertTrue(res.motor_running)
		self.assertEqual(res.gateway_mode, "nodemcu_http")

		bad_client = NodeMcuHttpClient(
			"http://nodemcu.local",
			shared_secret="wrong-secret",
			transport=transport,
		)
		with self.assertRaises(NodeMcuClientError) as err:
			bad_client.execute(
				NodeMcuActuationRequest(
					command_id=uuid4(),
					device_id="motor-01",
					action="stop",
					parameters={},
					issued_at=datetime.now(timezone.utc),
				)
			)
		self.assertEqual(err.exception.code, "NODEMCU_HTTP_ERROR")

	def test_health_endpoints_report_gateway_and_database(self) -> None:
		status_code, body = self.request("GET", "/health", token="")
		self.assertEqual(status_code, 200)
		self.assertEqual(body["status"], "healthy")
		self.assertEqual(body["database"], "connected")
		self.assertEqual(body["gateway_mode"], "simulated")

	def test_simulated_gateway_syncs_from_persisted_sqlite_state(self) -> None:
		from datetime import datetime, timezone

		self.request(
			"POST",
			"/api/v1/devices/motor-01/state",
			{
				"device_id": "motor-01",
				"connected": True,
				"temperature": 61.5,
				"motor_running": True,
				"emergency_stop": False,
				"timestamp": datetime.now(timezone.utc).isoformat(),
			},
		)
		gateway = get_simulated_gateway()
		gateway.apply_fault_preset("motor-01", "nominal")
		self.assertFalse(gateway.read_state("motor-01").motor_running)

		synced = sync_simulated_gateway_from_db()
		self.assertGreaterEqual(synced, 1)
		restored = gateway.read_state("motor-01")
		self.assertTrue(restored.motor_running)
		self.assertEqual(restored.temperature, 61.5)

	def test_list_endpoints_support_offset_pagination_and_structured_json_logging(self) -> None:
		import logging

		for idx in range(3):
			self.request(
				"POST",
				"/api/v1/commands",
				{
					"agent_id": f"agent-{idx}",
					"action": "inspect",
					"target": "motor-01",
					"parameters": {},
					"requested_by": "op",
				},
			)

		_, page_one = self.request("GET", "/api/v1/commands?limit=2&offset=0")
		_, page_two = self.request("GET", "/api/v1/commands?limit=2&offset=2")
		self.assertEqual(len(page_one), 2)
		self.assertEqual(len(page_two), 1)
		self.assertNotIn(
			page_two[0]["command_id"],
			{item["command_id"] for item in page_one},
		)

		_, audit_p1 = self.request("GET", "/api/v1/audit?limit=2&offset=0")
		_, audit_p2 = self.request("GET", "/api/v1/audit?limit=2&offset=2")
		self.assertEqual(len(audit_p1), 2)
		self.assertEqual(len(audit_p2), 2)
		self.assertTrue(
			{e["event_id"] for e in audit_p1}.isdisjoint(
				{e["event_id"] for e in audit_p2}
			)
		)

		record = logging.LogRecord(
			name="aegis.test",
			level=logging.INFO,
			pathname=__file__,
			lineno=1,
			msg="Structured check",
			args=(),
			exc_info=None,
		)
		record.request_id = "req-123"
		formatted = json.loads(JsonLogFormatter().format(record))
		self.assertEqual(formatted["logger"], "aegis.test")
		self.assertEqual(formatted["message"], "Structured check")
		self.assertEqual(formatted["request_id"], "req-123")

	def test_gateway_failure_records_execution_failed_audit_event(self) -> None:
		from app.integrations.device_gateway import DeviceGatewayError

		self.request(
			"POST",
			"/api/v1/devices/motor-01/simulate-fault",
			{"preset": "nominal"},
		)
		_, cmd = self.request(
			"POST",
			"/api/v1/commands",
			{
				"agent_id": "agent-planner",
				"action": "start",
				"target": "motor-01",
				"parameters": {"target_rpm": 1400},
				"requested_by": "op",
			},
		)
		command_id = cmd["command_id"]
		self.request(
			"POST",
			f"/api/v1/approvals/{command_id}",
			{"decision": "APPROVE", "operator_id": "op", "reason": "Approved."},
		)

		with patch(
			"app.integrations.device_gateway.SimulatedNodeMcuGateway.execute_action",
			side_effect=DeviceGatewayError("SIM_GATEWAY_TIMEOUT", "Simulated timeout."),
		):
			exec_status, exec_body = self.request(
				"POST", f"/api/v1/commands/{command_id}/execute"
			)

		self.assertEqual(exec_status, 502)
		self.assertEqual(exec_body["detail"]["code"], "GATEWAY_SIM_GATEWAY_TIMEOUT")
		_, events = self.request("GET", f"/api/v1/audit/{command_id}")
		self.assertEqual(events[-1]["event_type"], "EXECUTION_FAILED")
		self.assertEqual(events[-1]["decision"], "DENY")
		self.assertEqual(events[-1]["reason_code"], "GATEWAY_SIM_GATEWAY_TIMEOUT")

	def test_end_to_end_http_simulator_execution_without_hardware(self) -> None:
		from app.integrations.device_gateway import HttpNodeMcuGateway

		secret = "e2e-http-sim-secret-32-chars-minimum"
		sim_app = create_simulator_app(shared_secret=secret)

		def _asgi_sync_handler(request: httpx.Request) -> httpx.Response:
			async def _call() -> httpx.Response:
				async with httpx.AsyncClient(
					transport=httpx.ASGITransport(app=sim_app),
					base_url="http://nodemcu.local",
				) as async_client:
					resp = await async_client.request(
						request.method,
						str(request.url),
						headers=request.headers,
						content=request.content,
					)
					return httpx.Response(
						status_code=resp.status_code,
						headers=resp.headers,
						content=resp.content,
					)

			return asyncio.run(_call())

		http_gateway = HttpNodeMcuGateway(
			NodeMcuHttpClient(
				"http://nodemcu.local",
				shared_secret=secret,
				transport=httpx.MockTransport(_asgi_sync_handler),
			)
		)

		with patch(
			"app.services.execution_service.get_device_gateway",
			return_value=http_gateway,
		):
			self.request(
				"POST",
				"/api/v1/devices/motor-01/simulate-fault",
				{"preset": "nominal"},
			)
			_, cmd = self.request(
				"POST",
				"/api/v1/commands",
				{
					"agent_id": "agent-planner",
					"action": "start",
					"target": "motor-01",
					"parameters": {"target_rpm": 1350},
					"requested_by": "op",
				},
			)
			command_id = cmd["command_id"]
			self.request(
				"POST",
				f"/api/v1/approvals/{command_id}",
				{"decision": "APPROVE", "operator_id": "op", "reason": "Safe."},
			)
			exec_status, exec_body = self.request(
				"POST", f"/api/v1/commands/{command_id}/execute"
			)

		self.assertEqual(exec_status, 200)
		self.assertEqual(exec_body["gateway_mode"], "nodemcu_http")
		self.assertTrue(exec_body["device_state"]["motor_running"])
		_, events = self.request("GET", f"/api/v1/audit/{command_id}")
		self.assertEqual(events[-1]["event_type"], "EXECUTION_SUCCEEDED")


if __name__ == "__main__":
	unittest.main()
