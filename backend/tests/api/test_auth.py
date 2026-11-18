import asyncio
import json
import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from unittest.mock import patch
from urllib.parse import urlencode
from uuid import uuid4

import jwt

from app.core.config import get_auth_settings
from app.main import app
from app.repositories.operator_repository import (
	assign_operator_role,
	create_operator_account,
)
from app.services.auth_service import JWT_ALGORITHM, hash_password


class AuthenticationApiTests(unittest.TestCase):
	SECRET = "api-test-signing-secret-that-is-at-least-32-bytes"
	ISSUER = "project-aegis-api-test"
	AUDIENCE = "project-aegis-api-test-client"

	def setUp(self) -> None:
		self._temporary_directory = tempfile.TemporaryDirectory()
		self._environment = patch.dict(
			os.environ,
			{
				"AEGIS_DATABASE_PATH": str(
					Path(self._temporary_directory.name) / "auth-api.sqlite3"
				),
				"AEGIS_AUTH_ENABLED": "true",
				"AEGIS_AUTH_JWT_SIGNING_SECRET": self.SECRET,
				"AEGIS_AUTH_JWT_ISSUER": self.ISSUER,
				"AEGIS_AUTH_JWT_AUDIENCE": self.AUDIENCE,
				"AEGIS_AUTH_ACCESS_TOKEN_EXPIRY_MINUTES": "5",
			},
		)
		self._environment.start()
		get_auth_settings.cache_clear()
		self.username = "swagger-operator"
		self.password = "swagger-local-password"
		self.account = create_operator_account(
			self.username,
			hash_password(self.password),
			roles=("requester",),
		)

	def tearDown(self) -> None:
		get_auth_settings.cache_clear()
		self._environment.stop()
		self._temporary_directory.cleanup()

	def request(
		self,
		method: str,
		path: str,
		*,
		form: dict[str, str] | None = None,
		headers: dict[str, str] | None = None,
	) -> tuple[int, Any]:
		if form is not None:
			body = urlencode(form).encode("ascii")
			request_headers = [(b"content-type", b"application/x-www-form-urlencoded")]
		else:
			body = b""
			request_headers = []
		for key, value in (headers or {}).items():
			request_headers.append((key.lower().encode("ascii"), value.encode("ascii")))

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
				"headers": request_headers,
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

	def login(self, username: str | None = None, password: str | None = None):
		return self.request(
			"POST",
			"/api/v1/auth/token",
			form={
				"username": self.username if username is None else username,
				"password": self.password if password is None else password,
			},
		)

	def test_successful_swagger_form_login_and_current_operator(self) -> None:
		status_code, token_response = self.login()

		self.assertEqual(status_code, 200)
		self.assertEqual(token_response["token_type"], "bearer")
		self.assertNotIn("password", token_response)
		self.assertNotIn("password_hash", token_response)
		me_status, response = self.request(
			"GET",
			"/api/v1/auth/me",
			headers={"Authorization": f"Bearer {token_response['access_token']}"},
		)

		self.assertEqual(me_status, 200)
		self.assertEqual(response["operator_id"], str(self.account.operator_id))
		self.assertEqual(response["username"], self.username)
		self.assertTrue(response["is_active"])
		self.assertEqual(response["roles"], ["requester"])

	def test_invalid_username_and_password_use_generic_error(self) -> None:
		for username, password in (
			("unknown-user", self.password),
			(self.username, "wrong-password"),
		):
			with self.subTest(username=username):
				status_code, response = self.login(username, password)
				self.assertEqual(status_code, 401)
				self.assertEqual(response["detail"], "Incorrect username or password.")
				self.assertNotIn("password_hash", json.dumps(response))

	def test_inactive_account_cannot_log_in(self) -> None:
		from app.repositories.operator_repository import set_operator_active

		set_operator_active(self.account.operator_id, False)
		status_code, response = self.login()

		self.assertEqual(status_code, 401)
		self.assertEqual(response["detail"], "Incorrect username or password.")

	def test_me_rejects_missing_invalid_and_expired_tokens(self) -> None:
		missing_status, _ = self.request("GET", "/api/v1/auth/me")
		invalid_status, _ = self.request(
			"GET",
			"/api/v1/auth/me",
			headers={"Authorization": "Bearer malformed.token.value"},
		)
		now = datetime.now(timezone.utc)
		expired_token = jwt.encode(
			{
				"sub": str(self.account.operator_id),
				"iss": self.ISSUER,
				"aud": self.AUDIENCE,
				"iat": now - timedelta(minutes=2),
				"exp": now - timedelta(minutes=1),
			},
			self.SECRET,
			algorithm=JWT_ALGORITHM,
		)
		expired_status, _ = self.request(
			"GET",
			"/api/v1/auth/me",
			headers={"Authorization": f"Bearer {expired_token}"},
		)

		self.assertEqual(missing_status, 401)
		self.assertEqual(invalid_status, 401)
		self.assertEqual(expired_status, 401)

	def test_me_returns_current_database_roles(self) -> None:
		status_code, token_response = self.login()
		self.assertEqual(status_code, 200)
		assign_operator_role(self.account.operator_id, "auditor")

		me_status, response = self.request(
			"GET",
			"/api/v1/auth/me",
			headers={"Authorization": f"Bearer {token_response['access_token']}"},
		)

		self.assertEqual(me_status, 200)
		self.assertEqual(response["roles"], ["auditor", "requester"])

	def test_authentication_disabled_and_misconfigured_fail_closed(self) -> None:
		with patch.dict(os.environ, {"AEGIS_AUTH_ENABLED": "false"}):
			get_auth_settings.cache_clear()
			status_code, response = self.login()
			self.assertEqual(status_code, 503)
			self.assertEqual(response["detail"], "Authentication is unavailable.")

		with patch.dict(
			os.environ,
			{
				"AEGIS_AUTH_ENABLED": "true",
				"AEGIS_AUTH_JWT_SIGNING_SECRET": "",
			},
		):
			get_auth_settings.cache_clear()
			status_code, response = self.login()
			self.assertEqual(status_code, 503)
			self.assertEqual(response["detail"], "Authentication is unavailable.")

	def test_swagger_openapi_includes_oauth2_password_flow(self) -> None:
		openapi = app.openapi()
		schemes = openapi["components"]["securitySchemes"]
		oauth_scheme_name, oauth_scheme = next(iter(schemes.items()))

		self.assertEqual(oauth_scheme["type"], "oauth2")
		self.assertIn("password", oauth_scheme["flows"])
		self.assertEqual(
			oauth_scheme["flows"]["password"]["tokenUrl"],
			"/api/v1/auth/token",
		)
		self.assertIn("/api/v1/auth/me", openapi["paths"])
		self.assertIn(
			oauth_scheme_name,
			openapi["paths"]["/api/v1/auth/me"]["get"]["security"][0],
		)
		self.assertNotIn(
			"security",
			openapi["paths"]["/api/v1/auth/token"]["post"],
		)
		self.assertIn(
			oauth_scheme_name,
			openapi["paths"]["/api/v1/commands"]["post"]["security"][0],
		)


if __name__ == "__main__":
	unittest.main()