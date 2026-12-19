import asyncio
import json
import os
import sqlite3
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch
from uuid import UUID

from app.db.session import get_connection
from app.main import app
from app.repositories.operator_device_repository import assign_device_to_operator
from tests.api.auth_helpers import (
	create_test_operator,
	start_test_authentication,
	stop_test_authentication,
)


class AuditApiTests(unittest.TestCase):
	def setUp(self) -> None:
		self._temporary_directory = tempfile.TemporaryDirectory()
		self._database_environment = patch.dict(
			os.environ,
			{
				"AEGIS_DATABASE_PATH": str(
					Path(self._temporary_directory.name) / "audit.sqlite3"
				)
			},
		)
		self._database_environment.start()
		self._auth_environment = start_test_authentication()
		self.token, self.operator_id = create_test_operator(
			"audit-test-operator",
			("requester", "approver", "auditor"),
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
	) -> tuple[int, dict[str, object] | list[dict[str, object]]]:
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

	def create_command(self, action: str) -> str:
		status_code, response = self.request(
			"POST",
			"/api/v1/commands",
			{
				"agent_id": "agent-01",
				"action": action,
				"target": "line-01",
				"parameters": {},
				"requested_by": "requester-01",
			},
		)
		self.assertEqual(status_code, 202)
		self.assertIsInstance(response, dict)
		return response["command_id"]

	def test_command_and_approval_events_are_persistent_and_ordered(self) -> None:
		command_id = self.create_command("start")
		approval_status, _ = self.request(
			"POST",
			f"/api/v1/approvals/{command_id}",
			{
				"decision": "APPROVE",
				"operator_id": "operator-01",
				"reason": "Reviewed under procedure PR-4.",
			},
		)
		self.assertEqual(approval_status, 201)

		status_code, response = self.request("GET", f"/api/v1/audit/{command_id}")

		self.assertEqual(status_code, 200)
		self.assertIsInstance(response, list)
		events = response
		self.assertEqual(
			[event["event_type"] for event in events],
			["COMMAND_RECEIVED", "COMMAND_DECISION", "APPROVAL_GRANTED"],
		)
		self.assertEqual(events[0]["actor_id"], str(self.operator_id))
		self.assertEqual(events[1]["decision"], "REVIEW")
		self.assertEqual(
			events[1]["reason_code"], "STATE_CHANGE_REQUIRES_REVIEW"
		)
		self.assertEqual(events[2]["decision"], "APPROVE")
		self.assertEqual(events[2]["actor_id"], str(self.operator_id))
		self.assertEqual(events[2]["reason"], "Reviewed under procedure PR-4.")
		self.assertEqual(len({event["event_id"] for event in events}), len(events))
		for event in events:
			UUID(event["event_id"])
			timestamp = datetime.fromisoformat(event["timestamp"])
			self.assertEqual(timestamp.utcoffset(), timezone.utc.utcoffset(timestamp))

	def test_rejection_creates_approval_rejected_event(self) -> None:
		command_id = self.create_command("stop")
		self.request(
			"POST",
			f"/api/v1/approvals/{command_id}",
			{
				"decision": "REJECT",
				"operator_id": "operator-02",
				"reason": "Operating window is not approved.",
			},
		)

		status_code, response = self.request("GET", f"/api/v1/audit/{command_id}")

		self.assertEqual(status_code, 200)
		self.assertEqual(response[-1]["event_type"], "APPROVAL_REJECTED")
		self.assertEqual(response[-1]["decision"], "REJECT")
		self.assertEqual(response[-1]["reason_code"], "OPERATOR_REJECTED")

	def test_audit_rows_cannot_be_updated_or_deleted(self) -> None:
		command_id = self.create_command("inspect")
		connection = get_connection()
		try:
			for statement in (
				"UPDATE audit_events SET reason = 'overwritten'",
				"DELETE FROM audit_events",
			):
				with self.subTest(statement=statement):
					with self.assertRaises(sqlite3.IntegrityError):
						connection.execute(statement)
		finally:
			connection.close()

		status_code, response = self.request("GET", f"/api/v1/audit/{command_id}")
		self.assertEqual(status_code, 200)
		self.assertEqual(len(response), 2)

	def test_missing_command_history_returns_not_found(self) -> None:
		status_code, response = self.request(
			"GET", "/api/v1/audit/00000000-0000-0000-0000-000000000001"
		)

		self.assertEqual(status_code, 404)
		self.assertEqual(response["detail"]["code"], "AUDIT_HISTORY_NOT_FOUND")


if __name__ == "__main__":
	unittest.main()