import asyncio
import json
import os
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch
from uuid import UUID

from app.core.config import get_auth_settings, get_settings
from app.main import app
from app.repositories.audit_repository import get_events_for_command
from app.repositories.device_state_repository import get_latest_device_state
from app.repositories.operator_device_repository import (
	assign_device_to_operator,
	revoke_device_from_operator,
)
from app.repositories.operator_repository import set_operator_active
from tests.api.auth_helpers import (
	create_test_operator,
	start_test_authentication,
	stop_test_authentication,
)


class BusinessRouteAuthorizationTests(unittest.TestCase):
	def setUp(self) -> None:
		self._temporary_directory = tempfile.TemporaryDirectory()
		self._database_environment = patch.dict(
			os.environ,
			{
				"AEGIS_DATABASE_PATH": str(
					Path(self._temporary_directory.name) / "authorization.sqlite3"
				),
				"AEGIS_SAFETY_MINIMUM_OPERATING_TEMPERATURE_C": "0",
				"AEGIS_SAFETY_MAXIMUM_OPERATING_TEMPERATURE_C": "100",
				"AEGIS_SAFETY_MAXIMUM_STATE_AGE_SECONDS": "600",
			},
		)
		self._database_environment.start()
		get_settings.cache_clear()
		self._auth_environment = start_test_authentication()
		self.accounts: dict[str, UUID] = {}
		self.tokens: dict[str, str] = {}
		for role in ("requester", "approver", "simulator", "auditor", "operator_admin"):
			token, operator_id = create_test_operator(f"{role}-user", (role,))
			self.tokens[role] = token
			self.accounts[role] = operator_id

	def tearDown(self) -> None:
		get_auth_settings.cache_clear()
		get_settings.cache_clear()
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
	) -> tuple[int, object]:
		body = b"" if payload is None else json.dumps(payload).encode("utf-8")
		headers = [(b"content-type", b"application/json")]
		if token is not None:
			headers.append((b"authorization", f"Bearer {token}".encode("ascii")))

		async def send_request() -> list[dict[str, object]]:
			messages: list[dict[str, object]] = []
			request_sent = False

			async def receive() -> dict[str, object]:
				nonlocal request_sent
				if request_sent:
					return {"type": "http.disconnect"}
				request_sent = True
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

	def command_payload(
		self,
		action: str = "inspect",
		target: str = "device-authz",
		requested_by: str = "body-spoofed-requester",
	) -> dict[str, object]:
		return {
			"agent_id": "agent-01",
			"action": action,
			"target": target,
			"parameters": {},
			"requested_by": requested_by,
		}

	def approval_payload(self) -> dict[str, object]:
		return {
			"decision": "APPROVE",
			"operator_id": "body-spoofed-approver",
			"reason": "Reviewed under test procedure.",
		}

	def state_payload(
		self,
		device_id: str = "device-authz",
		*,
		temperature: float = 40.0,
	) -> dict[str, object]:
		return {
			"device_id": device_id,
			"connected": True,
			"temperature": temperature,
			"motor_running": False,
			"emergency_stop": False,
			"timestamp": datetime.now(timezone.utc).isoformat(),
		}

	def test_every_business_route_rejects_missing_and_invalid_tokens(self) -> None:
		command_id = "00000000-0000-0000-0000-000000000001"
		requests = (
			("POST", "/api/v1/commands", self.command_payload()),
			("POST", f"/api/v1/approvals/{command_id}", self.approval_payload()),
			("GET", f"/api/v1/approvals/{command_id}", None),
			("POST", f"/api/v1/commands/{command_id}/simulate", None),
			("GET", "/api/v1/devices/device-authz/state", None),
			("POST", "/api/v1/devices/device-authz/state", self.state_payload()),
			("GET", f"/api/v1/audit/{command_id}", None),
		)
		for method, path, payload in requests:
			with self.subTest(method=method, path=path, token="missing"):
				status_code, _ = self.request(method, path, payload)
				self.assertEqual(status_code, 401)
			with self.subTest(method=method, path=path, token="invalid"):
				status_code, _ = self.request(
					method,
					path,
					payload,
					token="not-a-valid-token",
				)
				self.assertEqual(status_code, 401)

	def test_each_business_permission_is_isolated_by_existing_role(self) -> None:
		assign_device_to_operator(self.accounts["simulator"], "device-authz")
		for role in ("requester", "approver", "auditor", "operator_admin"):
			assign_device_to_operator(self.accounts[role], "device-authz")
			assign_device_to_operator(self.accounts[role], "other-device")

		command_status, command_response = self.request(
			"POST",
			"/api/v1/commands",
			self.command_payload("start", requested_by="spoofed-requester"),
			token=self.tokens["requester"],
		)
		self.assertEqual(command_status, 202)
		command_id = command_response["command_id"]
		command_uuid = UUID(command_id)
		command_events = get_events_for_command(command_uuid)
		self.assertEqual(command_events[0].actor_id, str(self.accounts["requester"]))

		for role in ("requester", "simulator", "auditor", "operator_admin"):
			with self.subTest(permission="commands:approve", role=role):
				status_code, _ = self.request(
					"POST",
					f"/api/v1/approvals/{command_id}",
					self.approval_payload(),
					token=self.tokens[role],
				)
				self.assertEqual(status_code, 403)

		approval_status, approval_response = self.request(
			"POST",
			f"/api/v1/approvals/{command_id}",
			self.approval_payload(),
			token=self.tokens["approver"],
		)
		self.assertEqual(approval_status, 201)
		self.assertEqual(approval_response["operator_id"], str(self.accounts["approver"]))
		approval_events = get_events_for_command(command_uuid)
		self.assertEqual(approval_events[-1].actor_id, str(self.accounts["approver"]))

		state_status, _ = self.request(
			"POST",
			"/api/v1/devices/device-authz/state",
			self.state_payload(),
			token=self.tokens["simulator"],
		)
		self.assertEqual(state_status, 200)
		read_status, _ = self.request(
			"GET",
			"/api/v1/devices/device-authz/state",
			token=self.tokens["simulator"],
		)
		self.assertEqual(read_status, 200)

		for role in ("requester", "approver", "auditor", "operator_admin"):
			with self.subTest(permission="device_state:read", role=role):
				status_code, _ = self.request(
					"GET",
					"/api/v1/devices/device-authz/state",
					token=self.tokens[role],
				)
				self.assertEqual(status_code, 403)

		simulation_status, simulation_response = self.request(
			"POST",
			f"/api/v1/commands/{command_id}/simulate",
			token=self.tokens["simulator"],
		)
		self.assertEqual(simulation_status, 200)
		self.assertEqual(simulation_response["result"]["physical_command_sent"], "false")
		for role in ("requester", "approver", "auditor", "operator_admin"):
			with self.subTest(permission="simulation:run", role=role):
				status_code, _ = self.request(
					"POST",
					f"/api/v1/commands/{command_id}/simulate",
					token=self.tokens[role],
				)
				self.assertEqual(status_code, 403)

		audit_status, _ = self.request(
			"GET",
			f"/api/v1/audit/{command_id}",
			token=self.tokens["auditor"],
		)
		self.assertEqual(audit_status, 200)
		for role in ("requester", "approver", "simulator", "operator_admin"):
			with self.subTest(permission="audit:read", role=role):
				status_code, _ = self.request(
					"GET",
					f"/api/v1/audit/{command_id}",
					token=self.tokens[role],
				)
				self.assertEqual(status_code, 403)

	def test_revoking_assignment_immediately_blocks_device_read_and_write(self) -> None:
		operator_id = self.accounts["simulator"]
		device_id = "revocation-device"
		assign_device_to_operator(operator_id, device_id)
		post_status, _ = self.request(
			"POST",
			f"/api/v1/devices/{device_id}/state",
			self.state_payload(device_id),
			token=self.tokens["simulator"],
		)
		self.assertEqual(post_status, 200)
		before_revoke = get_latest_device_state(device_id)
		self.assertIsNotNone(before_revoke)

		self.assertTrue(revoke_device_from_operator(operator_id, device_id))
		read_status, _ = self.request(
			"GET",
			f"/api/v1/devices/{device_id}/state",
			token=self.tokens["simulator"],
		)
		post_status, _ = self.request(
			"POST",
			f"/api/v1/devices/{device_id}/state",
			self.state_payload(device_id, temperature=20.0),
			token=self.tokens["simulator"],
		)

		self.assertEqual(read_status, 403)
		self.assertEqual(post_status, 403)
		self.assertEqual(get_latest_device_state(device_id), before_revoke)

	def test_simulate_requires_device_assignment(self) -> None:
		assign_device_to_operator(self.accounts["simulator"], "assigned-sim-device")
		assign_device_to_operator(self.accounts["requester"], "unassigned-sim-device")

		cmd_status, cmd_body = self.request(
			"POST",
			"/api/v1/commands",
			self.command_payload("inspect", target="unassigned-sim-device"),
			token=self.tokens["requester"],
		)
		self.assertEqual(cmd_status, 202)

		sim_status, _ = self.request(
			"POST",
			f"/api/v1/commands/{cmd_body['command_id']}/simulate",
			token=self.tokens["simulator"],
		)
		self.assertEqual(sim_status, 403)

	def test_read_approval_requires_approver_permission(self) -> None:
		assign_device_to_operator(self.accounts["simulator"], "approval-read-device")
		command_status, command_response = self.request(
			"POST",
			"/api/v1/commands",
			self.command_payload("start", target="approval-read-device"),
			token=self.tokens["requester"],
		)
		self.assertEqual(command_status, 202)
		command_id = command_response["command_id"]

		approval_status, _ = self.request(
			"POST",
			f"/api/v1/approvals/{command_id}",
			self.approval_payload(),
			token=self.tokens["approver"],
		)
		self.assertEqual(approval_status, 201)

		read_status, approval = self.request(
			"GET",
			f"/api/v1/approvals/{command_id}",
			token=self.tokens["approver"],
		)
		self.assertEqual(read_status, 200)
		self.assertEqual(approval["decision"], "APPROVE")
		self.assertEqual(approval["operator_id"], str(self.accounts["approver"]))

		for role in ("requester", "simulator", "auditor"):
			with self.subTest(role=role):
				status_code, _ = self.request(
					"GET",
					f"/api/v1/approvals/{command_id}",
					token=self.tokens[role],
				)
				self.assertEqual(status_code, 403)

		for token in (None, "invalid-bearer-token"):
			with self.subTest(token=token):
				status_code, _ = self.request(
					"GET",
					f"/api/v1/approvals/{command_id}",
					token=token,
				)
				self.assertEqual(status_code, 401)

	def test_inactive_operator_token_is_rejected_on_business_routes(self) -> None:
		set_operator_active(self.accounts["requester"], False)

		status_code, _ = self.request(
			"POST",
			"/api/v1/commands",
			self.command_payload(),
			token=self.tokens["requester"],
		)

		self.assertEqual(status_code, 401)

	def test_disabled_or_misconfigured_authentication_fails_closed(self) -> None:
		with patch.dict(os.environ, {"AEGIS_AUTH_ENABLED": "false"}):
			get_auth_settings.cache_clear()
			status_code, _ = self.request(
				"POST",
				"/api/v1/commands",
				self.command_payload(),
				token=self.tokens["requester"],
			)
			self.assertEqual(status_code, 503)

		with patch.dict(
			os.environ,
			{
				"AEGIS_AUTH_ENABLED": "true",
				"AEGIS_AUTH_JWT_SIGNING_SECRET": "",
			},
		):
			get_auth_settings.cache_clear()
			status_code, _ = self.request(
				"POST",
				"/api/v1/commands",
				self.command_payload(),
				token=self.tokens["requester"],
			)
			self.assertEqual(status_code, 503)

	def test_every_business_route_is_documented_with_its_required_scope(self) -> None:
		openapi = app.openapi()
		paths_and_scopes = {
			("/api/v1/commands", "post"): "commands:submit",
			("/api/v1/approvals/{command_id}", "post"): "commands:approve",
			("/api/v1/approvals/{command_id}", "get"): "commands:approve",
			("/api/v1/commands/{command_id}/simulate", "post"): "simulation:run",
			("/api/v1/devices/{device_id}/state", "get"): "device_state:read",
			("/api/v1/devices/{device_id}/state", "post"): "telemetry:write",
			("/api/v1/audit/{command_id}", "get"): "audit:read",
		}
		for (path, method), required_scope in paths_and_scopes.items():
			with self.subTest(path=path, method=method):
				operation = openapi["paths"][path][method]
				self.assertIn(
					required_scope,
					operation["security"][0]["OAuth2PasswordBearer"],
				)


if __name__ == "__main__":
	unittest.main()