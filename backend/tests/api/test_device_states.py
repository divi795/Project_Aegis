import asyncio
import json
import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from app.main import app
from app.repositories import device_state_repository
from app.repositories.operator_device_repository import assign_device_to_operator
from tests.api.auth_helpers import (
	create_test_operator,
	start_test_authentication,
	stop_test_authentication,
)


class DeviceStateApiTests(unittest.TestCase):
	def setUp(self) -> None:
		self._temporary_directory = tempfile.TemporaryDirectory()
		self._database_environment = patch.dict(
			os.environ,
			{
				"AEGIS_DATABASE_PATH": str(
					Path(self._temporary_directory.name) / "device-states.sqlite3"
				)
			},
		)
		self._database_environment.start()
		self._auth_environment = start_test_authentication()
		self.token, self.operator_id = create_test_operator(
			"state-simulator", ("simulator",)
		)
		for device_id in (
			"device-01",
			"device-02",
			"unknown",
			"future-device",
			"boundary-device",
		):
			assign_device_to_operator(self.operator_id, device_id)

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

	def state_payload(
		self,
		device_id: str,
		*,
		timestamp: datetime | None = None,
		temperature: float = 42.0,
	) -> dict[str, object]:
		return {
			"device_id": device_id,
			"connected": True,
			"temperature": temperature,
			"motor_running": False,
			"emergency_stop": False,
			"timestamp": (timestamp or datetime.now(timezone.utc)).isoformat(),
		}

	def test_post_persists_state_and_get_returns_it(self) -> None:
		payload = self.state_payload("device-01")
		post_status, posted = self.request(
			"POST", "/api/v1/devices/device-01/state", payload
		)

		get_status, stored = self.request("GET", "/api/v1/devices/device-01/state")

		self.assertEqual(post_status, 200)
		self.assertEqual(get_status, 200)
		self.assertEqual(stored, posted)
		self.assertEqual(stored["device_id"], "device-01")

	def test_invalid_state_is_rejected(self) -> None:
		payload = self.state_payload("device-01", temperature=151.0)

		status_code, _ = self.request(
			"POST", "/api/v1/devices/device-01/state", payload
		)

		self.assertEqual(status_code, 422)

	def test_path_and_body_device_ids_must_match(self) -> None:
		status_code, response = self.request(
			"POST",
			"/api/v1/devices/device-01/state",
			self.state_payload("device-02"),
		)

		self.assertEqual(status_code, 422)
		self.assertEqual(response["detail"]["code"], "DEVICE_ID_MISMATCH")

	def test_multiple_devices_keep_independent_latest_states(self) -> None:
		first = self.state_payload("device-01", temperature=35.0)
		second = self.state_payload("device-02", temperature=65.0)
		self.request("POST", "/api/v1/devices/device-01/state", first)
		self.request("POST", "/api/v1/devices/device-02/state", second)

		first_status, stored_first = self.request("GET", "/api/v1/devices/device-01/state")
		second_status, stored_second = self.request("GET", "/api/v1/devices/device-02/state")

		self.assertEqual(first_status, 200)
		self.assertEqual(second_status, 200)
		self.assertEqual(stored_first["temperature"], 35.0)
		self.assertEqual(stored_second["temperature"], 65.0)

	def test_older_timestamp_is_rejected_without_overwriting_newer_state(self) -> None:
		newer_time = datetime.now(timezone.utc)
		older_time = newer_time - timedelta(seconds=1)
		self.request(
			"POST",
			"/api/v1/devices/device-01/state",
			self.state_payload("device-01", timestamp=newer_time, temperature=50.0),
		)

		post_status, post_response = self.request(
			"POST",
			"/api/v1/devices/device-01/state",
			self.state_payload("device-01", timestamp=older_time, temperature=20.0),
		)
		get_status, stored = self.request("GET", "/api/v1/devices/device-01/state")

		self.assertEqual(post_status, 409)
		self.assertEqual(post_response["detail"]["code"], "STATE_TIMESTAMP_NOT_NEWER")
		self.assertEqual(get_status, 200)
		self.assertEqual(stored["temperature"], 50.0)

	def test_equal_timestamp_is_rejected_without_overwriting_state(self) -> None:
		state_time = datetime.now(timezone.utc) - timedelta(seconds=1)
		self.request(
			"POST",
			"/api/v1/devices/device-01/state",
			self.state_payload("device-01", timestamp=state_time, temperature=50.0),
		)

		post_status, post_response = self.request(
			"POST",
			"/api/v1/devices/device-01/state",
			self.state_payload("device-01", timestamp=state_time, temperature=20.0),
		)
		get_status, stored = self.request("GET", "/api/v1/devices/device-01/state")

		self.assertEqual(post_status, 409)
		self.assertEqual(post_response["detail"]["code"], "STATE_TIMESTAMP_NOT_NEWER")
		self.assertEqual(get_status, 200)
		self.assertEqual(stored["temperature"], 50.0)

	def test_future_timestamp_without_existing_state_is_rejected(self) -> None:
		server_time = datetime(2026, 11, 14, 12, 0, tzinfo=timezone.utc)
		payload = self.state_payload(
			"future-device",
			timestamp=server_time + timedelta(microseconds=1),
		)
		with patch.object(device_state_repository, "_utc_now", return_value=server_time):
			status_code, response = self.request(
				"POST", "/api/v1/devices/future-device/state", payload
			)

		self.assertEqual(status_code, 422)
		self.assertEqual(response["detail"]["code"], "STATE_TIMESTAMP_IN_FUTURE")
		get_status, get_response = self.request(
			"GET", "/api/v1/devices/future-device/state"
		)
		self.assertEqual(get_status, 404)
		self.assertEqual(get_response["detail"]["code"], "DEVICE_STATE_NOT_FOUND")

	def test_future_timestamp_rejection_preserves_existing_state(self) -> None:
		server_time = datetime(2026, 11, 14, 12, 0, tzinfo=timezone.utc)
		previous_time = server_time - timedelta(seconds=1)
		self.request(
			"POST",
			"/api/v1/devices/device-01/state",
			self.state_payload("device-01", timestamp=previous_time, temperature=50.0),
		)

		future_payload = self.state_payload(
			"device-01",
			timestamp=server_time + timedelta(seconds=1),
			temperature=20.0,
		)
		with patch.object(device_state_repository, "_utc_now", return_value=server_time):
			post_status, post_response = self.request(
				"POST", "/api/v1/devices/device-01/state", future_payload
			)

		self.assertEqual(post_status, 422)
		self.assertEqual(post_response["detail"]["code"], "STATE_TIMESTAMP_IN_FUTURE")
		get_status, stored = self.request("GET", "/api/v1/devices/device-01/state")
		self.assertEqual(get_status, 200)
		self.assertEqual(stored["temperature"], 50.0)
		self.assertEqual(datetime.fromisoformat(stored["timestamp"]), previous_time)

	def test_timestamp_equal_to_server_time_is_accepted(self) -> None:
		server_time = datetime(2026, 11, 14, 12, 0, tzinfo=timezone.utc)
		payload = self.state_payload("boundary-device", timestamp=server_time)

		with patch.object(device_state_repository, "_utc_now", return_value=server_time):
			status_code, response = self.request(
				"POST", "/api/v1/devices/boundary-device/state", payload
			)

		self.assertEqual(status_code, 200)
		self.assertEqual(datetime.fromisoformat(response["timestamp"]), server_time)

	def test_missing_device_state_returns_not_found(self) -> None:
		status_code, response = self.request("GET", "/api/v1/devices/unknown/state")

		self.assertEqual(status_code, 404)
		self.assertEqual(response["detail"]["code"], "DEVICE_STATE_NOT_FOUND")

	def test_client_attempting_to_spoof_provenance_is_rejected_with_422(self) -> None:
		payload = self.state_payload("device-01")
		payload["provenance"] = "DEVICE_AUTHENTICATED"

		status_code, response = self.request(
			"POST", "/api/v1/devices/device-01/state", payload
		)
		self.assertEqual(status_code, 422)

		payload = self.state_payload("device-01")
		payload["reporter_operator_id"] = str(self.operator_id)

		status_code, response = self.request(
			"POST", "/api/v1/devices/device-01/state", payload
		)
		self.assertEqual(status_code, 422)

	def test_post_assigns_operator_reported_provenance_and_audit_event_is_created(self) -> None:
		payload = self.state_payload("device-01", temperature=28.0)
		post_status, posted = self.request(
			"POST", "/api/v1/devices/device-01/state", payload
		)
		self.assertEqual(post_status, 200)
		self.assertEqual(posted["provenance"], "OPERATOR_REPORTED")
		self.assertEqual(posted["reporter_operator_id"], str(self.operator_id))

		get_status, stored = self.request("GET", "/api/v1/devices/device-01/state")
		self.assertEqual(get_status, 200)
		self.assertEqual(stored["provenance"], "OPERATOR_REPORTED")
		self.assertEqual(stored["reporter_operator_id"], str(self.operator_id))

		from app.repositories.telemetry_audit_repository import get_telemetry_audit_events
		events = get_telemetry_audit_events("device-01")
		self.assertEqual(len(events), 1)
		self.assertEqual(events[0].provenance, "OPERATOR_REPORTED")
		self.assertEqual(str(events[0].reporter_operator_id), str(self.operator_id))

	def test_audit_insertion_failure_rolls_back_state_update(self) -> None:
		import sqlite3
		payload = self.state_payload("device-01", temperature=33.0)
		with patch(
			"app.repositories.device_state_repository.insert_telemetry_audit_event",
			side_effect=sqlite3.OperationalError("simulated audit insert failure"),
		):
			with self.assertRaises(sqlite3.OperationalError):
				self.request("POST", "/api/v1/devices/device-01/state", payload)

		get_status, _ = self.request("GET", "/api/v1/devices/device-01/state")
		self.assertEqual(get_status, 404)

	def test_legacy_telemetry_visible_through_get(self) -> None:
		from app.db.session import get_connection
		con = get_connection()
		try:
			con.execute(
				"""
				INSERT INTO device_states (
					device_id, connected, temperature, motor_running, emergency_stop, timestamp,
					provenance, reporter_operator_id
				) VALUES (?, 1, 22.0, 0, 0, ?, 'LEGACY_UNVERIFIED', NULL)
				""",
				("device-01", datetime.now(timezone.utc).isoformat()),
			)
			con.commit()
		finally:
			con.close()

		get_status, stored = self.request("GET", "/api/v1/devices/device-01/state")
		self.assertEqual(get_status, 200)
		self.assertEqual(stored["provenance"], "LEGACY_UNVERIFIED")
		self.assertIsNone(stored["reporter_operator_id"])
		self.assertEqual(stored["temperature"], 22.0)



if __name__ == "__main__":
	unittest.main()
