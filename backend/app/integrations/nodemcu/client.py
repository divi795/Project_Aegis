import hashlib
import hmac
from datetime import datetime, timezone
from typing import Any

import httpx
from pydantic import ValidationError

from app.integrations.nodemcu.schemas import (
	NodeMcuActuationRequest,
	NodeMcuActuationResponse,
	NodeMcuHealthResponse,
	NodeMcuTelemetrySnapshot,
)


class NodeMcuClientError(Exception):
	def __init__(self, code: str, message: str) -> None:
		self.code = code
		self.message = message
		super().__init__(message)


def sign_nodemcu_payload(payload_bytes: bytes, timestamp: str, secret: str) -> str:
	"""Create an HMAC-SHA256 signature over `<timestamp>.<json_body>`."""
	message = timestamp.encode("utf-8") + b"." + payload_bytes
	return hmac.new(secret.encode("utf-8"), message, hashlib.sha256).hexdigest()


class NodeMcuHttpClient:
	"""HTTP client for a physical NodeMCU ESP8266/ESP32 or HTTP device simulator."""

	def __init__(
		self,
		base_url: str,
		*,
		shared_secret: str | None = None,
		timeout_seconds: float = 3.0,
		transport: httpx.BaseTransport | None = None,
	) -> None:
		cleaned_url = base_url.strip().rstrip("/")
		if not cleaned_url:
			raise NodeMcuClientError(
				"NODEMCU_CONFIG_INVALID",
				"NodeMCU base URL must not be empty.",
			)
		self.base_url = cleaned_url
		self.shared_secret = shared_secret
		self.timeout_seconds = timeout_seconds
		self._transport = transport

	def _headers(self, body: bytes) -> dict[str, str]:
		headers = {"Content-Type": "application/json"}
		if self.shared_secret:
			timestamp = datetime.now(timezone.utc).isoformat()
			headers["X-Aegis-Timestamp"] = timestamp
			headers["X-Aegis-Signature"] = sign_nodemcu_payload(
				body, timestamp, self.shared_secret
			)
		return headers

	def _request(
		self,
		method: str,
		path: str,
		*,
		json_body: dict[str, Any] | None = None,
	) -> dict[str, Any]:
		import json

		body_bytes = (
			b""
			if json_body is None
			else json.dumps(json_body, separators=(",", ":"), sort_keys=True).encode("utf-8")
		)
		headers = self._headers(body_bytes)
		try:
			with httpx.Client(
				base_url=self.base_url,
				timeout=self.timeout_seconds,
				transport=self._transport,
			) as client:
				response = client.request(
					method,
					path,
					content=body_bytes if json_body is not None else None,
					headers=headers,
				)
		except httpx.HTTPError as error:
			raise NodeMcuClientError(
				"NODEMCU_UNREACHABLE",
				f"Unable to reach NodeMCU endpoint '{self.base_url}{path}': {error}",
			) from error

		if response.status_code >= 400:
			raise NodeMcuClientError(
				"NODEMCU_HTTP_ERROR",
				f"NodeMCU returned HTTP {response.status_code}: {response.text}",
			)

		try:
			data = response.json()
		except ValueError as error:
			raise NodeMcuClientError(
				"NODEMCU_INVALID_RESPONSE",
				"NodeMCU returned non-JSON response payload.",
			) from error

		if not isinstance(data, dict):
			raise NodeMcuClientError(
				"NODEMCU_INVALID_RESPONSE",
				"NodeMCU response payload must be a JSON object.",
			)
		return data

	def health(self) -> NodeMcuHealthResponse:
		data = self._request("GET", "/health")
		try:
			return NodeMcuHealthResponse.model_validate(data)
		except ValidationError as error:
			raise NodeMcuClientError(
				"NODEMCU_INVALID_RESPONSE",
				f"Invalid NodeMCU health payload: {error}",
			) from error

	def get_state(self, device_id: str) -> NodeMcuTelemetrySnapshot:
		data = self._request("GET", f"/devices/{device_id}/state")
		try:
			return NodeMcuTelemetrySnapshot.model_validate(data)
		except ValidationError as error:
			raise NodeMcuClientError(
				"NODEMCU_INVALID_RESPONSE",
				f"Invalid NodeMCU state payload: {error}",
			) from error

	def execute(self, request: NodeMcuActuationRequest) -> NodeMcuActuationResponse:
		payload = request.model_dump(mode="json")
		data = self._request("POST", "/execute", json_body=payload)
		try:
			return NodeMcuActuationResponse.model_validate(data)
		except ValidationError as error:
			raise NodeMcuClientError(
				"NODEMCU_INVALID_RESPONSE",
				f"Invalid NodeMCU execution payload: {error}",
			) from error

	def inject_fault(self, device_id: str, preset: str) -> NodeMcuTelemetrySnapshot:
		data = self._request(
			"POST",
			f"/devices/{device_id}/fault",
			json_body={"preset": preset},
		)
		try:
			return NodeMcuTelemetrySnapshot.model_validate(data)
		except ValidationError as error:
			raise NodeMcuClientError(
				"NODEMCU_INVALID_RESPONSE",
				f"Invalid NodeMCU fault injection payload: {error}",
			) from error
