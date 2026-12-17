import asyncio
import json
import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch
from uuid import UUID

from app.db.session import get_connection
from app.main import app
from app.repositories.audit_repository import get_events_for_command
from app.repositories.operator_device_repository import assign_device_to_operator
from tests.api.auth_helpers import (
	create_test_operator,
	start_test_authentication,
	stop_test_authentication,
)


class ApprovalApiTests(unittest.TestCase):
	def setUp(self) -> None:
		self._temporary_directory = tempfile.TemporaryDirectory()
		self._database_environment = patch.dict(
			os.environ,
			{
				"AEGIS_DATABASE_PATH": str(
					Path(self._temporary_directory.name) / "approvals.sqlite3"
				)
			},
		)
		self._database_environment.start()
		self._auth_environment = start_test_authentication()
		self.token, self.operator_id = create_test_operator(
			"approval-operator",
			("requester", "approver"),
		)
		assign_device_to_operator(self.operator_id, "line-01")

	def tearDown(self) -> None:
		stop_test_authentication(self._auth_environment)
		self._database_environment.stop()
		self._temporary_directory.cleanup()

	def request(
		self,
		method: str,
		path: str,
		payload: dict[str, object] | None = None,
	) -> tuple[int, dict[str, object]]:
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

	def create_review_command(self) -> str:
		status_code, response = self.request(
			"POST",
			"/api/v1/commands",
			{
				"agent_id": "agent-01",
				"action": "start",
				"target": "line-01",
				"parameters": {},
				"requested_by": "requester-01",
			},
		)
		self.assertEqual(status_code, 202)
		return response["command_id"]

	def test_approval_is_saved_and_retrievable(self) -> None:
		command_id = self.create_review_command()
		status_code, response = self.request(
			"POST",
			f"/api/v1/approvals/{command_id}",
			{
				"decision": "APPROVE",
				"operator_id": "operator-01",
				"reason": "Reviewed under procedure PR-4.",
			},
		)

		self.assertEqual(status_code, 201)
		self.assertEqual(response["decision"], "APPROVE")
		self.assertEqual(response["operator_id"], str(self.operator_id))
		self.assertEqual(response["reason"], "Reviewed under procedure PR-4.")
		UUID(response["command_id"])
		self.assertTrue(response["decided_at"])

		read_status, saved_response = self.request(
			"GET", f"/api/v1/approvals/{command_id}"
		)
		self.assertEqual(read_status, 200)
		self.assertEqual(saved_response, response)

	def test_rejection_is_saved(self) -> None:
		command_id = self.create_review_command()
		status_code, response = self.request(
			"POST",
			f"/api/v1/approvals/{command_id}",
			{
				"decision": "REJECT",
				"operator_id": "operator-02",
				"reason": "Requested operating window is not approved.",
			},
		)

		self.assertEqual(status_code, 201)
		self.assertEqual(response["decision"], "REJECT")
		self.assertEqual(response["operator_id"], str(self.operator_id))

	def test_duplicate_decision_is_conflict(self) -> None:
		command_id = self.create_review_command()
		payload = {
			"decision": "APPROVE",
			"operator_id": "operator-01",
			"reason": "Reviewed.",
		}
		self.request("POST", f"/api/v1/approvals/{command_id}", payload)

		status_code, response = self.request(
			"POST", f"/api/v1/approvals/{command_id}", payload
		)

		self.assertEqual(status_code, 409)
		self.assertEqual(response["detail"]["code"], "DECISION_ALREADY_RECORDED")

	def test_non_review_and_unknown_commands_cannot_be_approved(self) -> None:
		_, allowed_command = self.request(
			"POST",
			"/api/v1/commands",
			{
				"agent_id": "agent-01",
				"action": "inspect",
				"target": "line-01",
				"parameters": {},
				"requested_by": "requester-01",
			},
		)
		payload = {
			"decision": "APPROVE",
			"operator_id": "operator-01",
			"reason": "Reviewed.",
		}

		state_status, state_response = self.request(
			"POST",
			f"/api/v1/approvals/{allowed_command['command_id']}",
			payload,
		)
		unknown_id = "00000000-0000-0000-0000-000000000001"
		unknown_status, unknown_response = self.request(
			"POST", f"/api/v1/approvals/{unknown_id}", payload
		)

		self.assertEqual(state_status, 409)
		self.assertEqual(state_response["detail"]["code"], "COMMAND_NOT_IN_REVIEW")
		self.assertEqual(unknown_status, 404)
		self.assertEqual(unknown_response["detail"]["code"], "COMMAND_NOT_FOUND")

	def test_operator_id_and_reason_are_required(self) -> None:
		command_id = self.create_review_command()
		status_code, _ = self.request(
			"POST",
			f"/api/v1/approvals/{command_id}",
			{"decision": "APPROVE", "reason": "Reviewed."},
		)

		self.assertEqual(status_code, 422)

	def test_expired_review_command_cannot_be_approved_and_is_audited(self) -> None:
		command_id = self.create_review_command()
		expired_at = (datetime.now(timezone.utc) - timedelta(seconds=5)).isoformat()
		connection = get_connection()
		try:
			connection.execute(
				"UPDATE command_metadata SET expires_at = ? WHERE command_id = ?",
				(expired_at, command_id),
			)
			connection.commit()
		finally:
			connection.close()

		status_code, response = self.request(
			"POST",
			f"/api/v1/approvals/{command_id}",
			{
				"decision": "APPROVE",
				"operator_id": "operator-01",
				"reason": "Late approval attempt.",
			},
		)

		self.assertEqual(status_code, 409)
		self.assertEqual(response["detail"]["code"], "COMMAND_REVIEW_EXPIRED")
		events = get_events_for_command(UUID(command_id))
		self.assertEqual(events[-1].event_type, "COMMAND_DECISION")
		self.assertEqual(events[-1].decision, "DENY")
		self.assertEqual(events[-1].reason_code, "COMMAND_REVIEW_EXPIRED")


if __name__ == "__main__":
	unittest.main()
