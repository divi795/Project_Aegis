from dataclasses import dataclass
from datetime import datetime, timezone
from threading import Lock
from typing import Any, Literal, Protocol
from uuid import UUID

from app.core.config import get_gateway_settings
from app.integrations.nodemcu.client import NodeMcuClientError, NodeMcuHttpClient
from app.integrations.nodemcu.schemas import (
	NodeMcuActuationRequest,
	NodeMcuActuationResponse,
	NodeMcuHealthResponse,
	NodeMcuTelemetrySnapshot,
)
from app.repositories.device_state_repository import (
	get_latest_device_state,
	list_all_device_states,
)

SimulationFaultPreset = Literal[
	"nominal",
	"overheat",
	"cool_down",
	"trip_estop",
	"clear_estop",
	"disconnect",
	"reconnect",
	"start_motor",
	"stop_motor",
]


class DeviceGatewayError(Exception):
	def __init__(self, code: str, message: str) -> None:
		self.code = code
		self.message = message
		super().__init__(message)


class DeviceGateway(Protocol):
	mode: Literal["simulated", "nodemcu_http"]

	def get_health(self, device_id: str = "motor-01") -> NodeMcuHealthResponse: ...

	def read_state(self, device_id: str) -> NodeMcuTelemetrySnapshot: ...

	def execute_action(
		self,
		*,
		command_id: UUID,
		device_id: str,
		action: str,
		parameters: dict[str, Any],
	) -> NodeMcuActuationResponse: ...

	def apply_fault_preset(
		self,
		device_id: str,
		preset: SimulationFaultPreset,
	) -> NodeMcuTelemetrySnapshot: ...


@dataclass
class _VirtualDeviceState:
	device_id: str
	connected: bool = True
	temperature: float = 42.5
	motor_running: bool = False
	emergency_stop: bool = False
	target_rpm: float = 0.0
	thermal_cutoff_c: float = 85.0
	updated_at: datetime = datetime.now(timezone.utc)

	def to_snapshot(self) -> NodeMcuTelemetrySnapshot:
		return NodeMcuTelemetrySnapshot(
			device_id=self.device_id,
			connected=self.connected,
			temperature=self.temperature,
			motor_running=self.motor_running,
			emergency_stop=self.emergency_stop,
			timestamp=self.updated_at,
			source="simulated_nodemcu_twin",
		)


class SimulatedNodeMcuGateway:
	"""In-process stateful NodeMCU virtual twin for hardware-free testing and demos."""

	mode: Literal["simulated", "nodemcu_http"] = "simulated"

	def __init__(self) -> None:
		self._lock = Lock()
		self._started_at = datetime.now(timezone.utc)
		self._devices: dict[str, _VirtualDeviceState] = {
			"motor-01": _VirtualDeviceState(device_id="motor-01"),
		}

	def _get_or_create(self, device_id: str) -> _VirtualDeviceState:
		device = self._devices.get(device_id)
		if device is None:
			device = _VirtualDeviceState(
				device_id=device_id,
				updated_at=datetime.now(timezone.utc),
			)
			self._devices[device_id] = device
		return device

	def get_health(self, device_id: str = "motor-01") -> NodeMcuHealthResponse:
		uptime = (datetime.now(timezone.utc) - self._started_at).total_seconds()
		return NodeMcuHealthResponse(
			status="online",
			device_id=device_id,
			firmware_version="sim-1.0.0",
			mode="simulated",
			uptime_seconds=max(0.0, round(uptime, 2)),
		)

	def read_state(self, device_id: str) -> NodeMcuTelemetrySnapshot:
		with self._lock:
			device = self._get_or_create(device_id)
			device.updated_at = datetime.now(timezone.utc)
			return device.to_snapshot()

	def sync_from_persisted(
		self,
		*,
		device_id: str,
		connected: bool,
		temperature: float,
		motor_running: bool,
		emergency_stop: bool,
	) -> None:
		with self._lock:
			device = self._get_or_create(device_id)
			device.connected = connected
			device.temperature = temperature
			device.motor_running = motor_running
			device.emergency_stop = emergency_stop
			device.updated_at = datetime.now(timezone.utc)

	def execute_action(
		self,
		*,
		command_id: UUID,
		device_id: str,
		action: str,
		parameters: dict[str, Any],
	) -> NodeMcuActuationResponse:
		normalized = action.strip().casefold()
		now = datetime.now(timezone.utc)

		with self._lock:
			device = self._get_or_create(device_id)
			if not device.connected and normalized not in {"enable", "reset", "inspect"}:
				raise DeviceGatewayError(
					"GATEWAY_DEVICE_DISCONNECTED",
					f"Simulated NodeMCU '{device_id}' is disconnected.",
				)
			if device.emergency_stop and normalized not in {"reset", "inspect", "stop"}:
				raise DeviceGatewayError(
					"GATEWAY_EMERGENCY_STOP_ACTIVE",
					f"Simulated NodeMCU '{device_id}' emergency stop is tripped.",
				)

			message = f"Simulated NodeMCU executed '{normalized}' on '{device_id}'."
			if normalized == "start":
				device.motor_running = True
				device.temperature = round(min(145.0, device.temperature + 4.5), 2)
				rpm = parameters.get("target_rpm")
				device.target_rpm = float(rpm) if isinstance(rpm, (int, float)) else 1450.0
				message = f"Relay energized on '{device_id}'; motor running at {device.target_rpm:.0f} RPM."
			elif normalized == "stop":
				device.motor_running = False
				device.target_rpm = 0.0
				device.temperature = round(max(22.0, device.temperature - 2.0), 2)
				message = f"Relay de-energized on '{device_id}'; motor stopped."
			elif normalized == "reset":
				device.connected = True
				device.emergency_stop = False
				device.motor_running = False
				device.target_rpm = 0.0
				device.temperature = 40.0
				message = f"Simulated NodeMCU '{device_id}' reset to nominal safe state."
			elif normalized == "enable":
				device.connected = True
				message = f"Simulated NodeMCU '{device_id}' enabled and online."
			elif normalized == "disable":
				device.connected = False
				device.motor_running = False
				device.target_rpm = 0.0
				message = f"Simulated NodeMCU '{device_id}' disabled safely."
			elif normalized in {"set", "configure"}:
				cutoff = parameters.get("thermal_cutoff_c")
				if isinstance(cutoff, (int, float)):
					device.thermal_cutoff_c = float(cutoff)
				rpm = parameters.get("max_speed_limit_rpm") or parameters.get("target_rpm")
				if isinstance(rpm, (int, float)) and device.motor_running:
					device.target_rpm = float(rpm)
				message = f"Configuration updated on simulated NodeMCU '{device_id}'."
			elif normalized == "inspect":
				message = f"Read-only telemetry snapshot captured from '{device_id}'."

			device.updated_at = now
			return NodeMcuActuationResponse(
				command_id=command_id,
				device_id=device_id,
				action=normalized,
				acknowledged=True,
				connected=device.connected,
				temperature=device.temperature,
				motor_running=device.motor_running,
				emergency_stop=device.emergency_stop,
				executed_at=now,
				gateway_mode="simulated",
				message=message,
			)

	def apply_fault_preset(
		self,
		device_id: str,
		preset: SimulationFaultPreset,
	) -> NodeMcuTelemetrySnapshot:
		now = datetime.now(timezone.utc)
		with self._lock:
			device = self._get_or_create(device_id)
			if preset == "nominal":
				device.connected = True
				device.temperature = 42.5
				device.motor_running = False
				device.emergency_stop = False
				device.target_rpm = 0.0
			elif preset == "overheat":
				device.temperature = 98.5
			elif preset == "cool_down":
				device.temperature = 38.0
			elif preset == "trip_estop":
				device.emergency_stop = True
				device.motor_running = False
				device.target_rpm = 0.0
			elif preset == "clear_estop":
				device.emergency_stop = False
			elif preset == "disconnect":
				device.connected = False
				device.motor_running = False
				device.target_rpm = 0.0
			elif preset == "reconnect":
				device.connected = True
			elif preset == "start_motor":
				if device.connected and not device.emergency_stop:
					device.motor_running = True
			elif preset == "stop_motor":
				device.motor_running = False
			device.updated_at = now
			return device.to_snapshot()


class HttpNodeMcuGateway:
	"""Gateway targeting a physical NodeMCU ESP8266/ESP32 or HTTP twin server."""

	mode: Literal["simulated", "nodemcu_http"] = "nodemcu_http"

	def __init__(self, client: NodeMcuHttpClient) -> None:
		self._client = client

	def get_health(self, device_id: str = "motor-01") -> NodeMcuHealthResponse:
		try:
			return self._client.health()
		except NodeMcuClientError as error:
			raise DeviceGatewayError(error.code, error.message) from error

	def read_state(self, device_id: str) -> NodeMcuTelemetrySnapshot:
		try:
			return self._client.get_state(device_id)
		except NodeMcuClientError as error:
			raise DeviceGatewayError(error.code, error.message) from error

	def execute_action(
		self,
		*,
		command_id: UUID,
		device_id: str,
		action: str,
		parameters: dict[str, Any],
	) -> NodeMcuActuationResponse:
		request = NodeMcuActuationRequest(
			command_id=command_id,
			device_id=device_id,
			action=action.strip().casefold(),
			parameters=parameters,
			issued_at=datetime.now(timezone.utc),
		)
		try:
			return self._client.execute(request)
		except NodeMcuClientError as error:
			raise DeviceGatewayError(error.code, error.message) from error

	def apply_fault_preset(
		self,
		device_id: str,
		preset: SimulationFaultPreset,
	) -> NodeMcuTelemetrySnapshot:
		try:
			return self._client.inject_fault(device_id, preset)
		except NodeMcuClientError as error:
			raise DeviceGatewayError(error.code, error.message) from error


_SIMULATED_GATEWAY = SimulatedNodeMcuGateway()


def get_simulated_gateway() -> SimulatedNodeMcuGateway:
	return _SIMULATED_GATEWAY


def sync_simulated_gateway_from_db(device_id: str | None = None) -> int:
	"""Hydrate the in-memory simulated twin from persisted SQLite device states."""
	states = (
		[state for state in (get_latest_device_state(device_id),) if state is not None]
		if device_id is not None
		else list_all_device_states()
	)
	for state in states:
		_SIMULATED_GATEWAY.sync_from_persisted(
			device_id=state.device_id,
			connected=state.connected,
			temperature=state.temperature,
			motor_running=state.motor_running,
			emergency_stop=state.emergency_stop,
		)
	return len(states)


def get_device_gateway() -> DeviceGateway:
	settings = get_gateway_settings()
	if settings.mode == "nodemcu_http":
		if not settings.nodemcu_base_url:
			raise DeviceGatewayError(
				"NODEMCU_CONFIG_INVALID",
				"AEGIS_GATEWAY_NODEMCU_BASE_URL must be set when AEGIS_GATEWAY_MODE=nodemcu_http.",
			)
		secret = (
			settings.nodemcu_shared_secret.get_secret_value()
			if settings.nodemcu_shared_secret is not None
			else None
		)
		return HttpNodeMcuGateway(
			NodeMcuHttpClient(
				settings.nodemcu_base_url,
				shared_secret=secret,
				timeout_seconds=settings.request_timeout_seconds,
			)
		)
	return _SIMULATED_GATEWAY
