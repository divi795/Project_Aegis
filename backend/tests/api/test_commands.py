import asyncio
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import UUID

from app.main import app
from tests.api.auth_helpers import (
	create_test_operator,
	start_test_authentication,
	stop_test_authentication,
)


class CommandApiTests(unittest.TestCase):
	def setUp(self) -> None:
		self._temporary_directory = tempfile.TemporaryDirectory()
		self._database_environment = patch.dict(
			os.environ,
			{
				"AEGIS_DATABASE_PATH": str(
					Path(self._temporary_directory.name) / "commands.sqlite3"
				)
			},
		)
		self._database_environment.start()
		self._auth_environment = start_test_authentication()
		self.token, self.operator_id = create_test_operator(
			"command-requester",
			("requester",),
		)

	def tearDown(self) -> None:
		stop_test_authentication(self._auth_environment)
		self._database_environment.stop()
		self._temporary_directory.cleanup()

	def post_command(self, payload: dict[str, object]) -> tuple[int, dict[str, object]]:
		async def send_request() -> list[dict[str, object]]:
			messages: list[dict[str, object]] = []
			request_sent = False

			async def receive() -> dict[str, object]:
				nonlocal request_sent
				if request_sent:
					return {"type": "http.disconnect"}
				request_sent = True
				return {
					"type": "http.request",
					"body": json.dumps(payload).encode("utf-8"),
					"more_body": False,
				}

			async def send(message: dict[str, object]) -> None:
				messages.append(message)

			scope: dict[str, object] = {
				"type": "http",
				"asgi": {"version": "3.0", "spec_version": "2.3"},
				"http_version": "1.1",
				"method": "POST",
				"scheme": "http",
				"path": "/api/v1/commands",
				"raw_path": b"/api/v1/commands",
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

	def test_valid_command_returns_received_with_unique_id(self) -> None:
		payload: dict[str, object] = {
			"agent_id": "agent-01",
			"action": "inspect",
			"target": "line-01",
			"parameters": {"depth": 2},
			"requested_by": "operator-01",
		}

		first_status, first_body = self.post_command(payload)
		second_status, second_body = self.post_command(payload)

		self.assertEqual(first_status, 202)
		self.assertEqual(first_body["status"], "RECEIVED")
		self.assertEqual(
			first_body["message"],
			"Command received; no device action has been executed.",
		)
		UUID(first_body["command_id"])
		self.assertNotEqual(first_body["command_id"], second_body["command_id"])

	def test_missing_or_invalid_fields_are_rejected(self) -> None:
		valid_payload: dict[str, object] = {
			"agent_id": "agent-01",
			"action": "inspect",
			"target": "line-01",
			"parameters": {"depth": 2},
			"requested_by": "operator-01",
		}
		invalid_payloads = [
			{key: value for key, value in valid_payload.items() if key != "action"},
			{**valid_payload, "parameters": []},
			{**valid_payload, "requested_by": "   "},
		]

		for payload in invalid_payloads:
			with self.subTest(payload=payload):
				response_status, _ = self.post_command(payload)
				self.assertEqual(response_status, 422)


if __name__ == "__main__":
	unittest.main()
