import time
from datetime import datetime, timezone
from uuid import UUID

from app.core.logging import get_logger
from app.integrations.device_gateway import (
	DeviceGatewayError,
	SimulationFaultPreset,
	get_device_gateway,
	sync_simulated_gateway_from_db,
)
from app.repositories.command_repository import get_command, get_command_summary
from app.repositories.execution_repository import (
	ExecutionRecord,
	ExecutionRepositoryError,
	get_execution,
	save_execution,
)
from app.schemas.device_state import DeviceState, PersistedDeviceState
from app.schemas.execution import ExecutionResponse
from app.schemas.safety import ExecutionEligibilityResult
from app.services.audit_service import (
	build_execution_succeeded_event,
	record_execution_failed,
)
from app.services.execution_guard_service import evaluate_execution_eligibility
from app.services.heartbeat_service import get_latest_heartbeat, record_heartbeat

logger = get_logger("execution")


class ExecutionWorkflowError(Exception):
	code: str


class ExecutionCommandNotFoundError(ExecutionWorkflowError):
	code = "COMMAND_NOT_FOUND"


class ExecutionAlreadyExistsError(ExecutionWorkflowError):
	code = "EXECUTION_ALREADY_EXISTS"


class ExecutionBlockedError(ExecutionWorkflowError):
	def __init__(self, guard_result: ExecutionEligibilityResult) -> None:
		self.code = guard_result.reason_code
		self.reason = guard_result.reason
		super().__init__(self.reason)


class ExecutionGatewayError(ExecutionWorkflowError):
	def __init__(self, code: str, message: str) -> None:
		self.code = code
		self.reason = message
		super().__init__(message)


def _fresh_utc_timestamp(device_id: str) -> datetime:
	latest = get_latest_heartbeat(device_id)
	now = datetime.now(timezone.utc)
	if latest is not None and now <= latest.timestamp:
		time.sleep(0.005)
		now = datetime.now(timezone.utc)
	return now


def execute_command(command_id: UUID, operator_id: UUID) -> ExecutionResponse:
	"""Validate safety/FSM eligibility, actuate the configured device gateway, and audit."""
	command = get_command(command_id)
	if command is None:
		raise ExecutionCommandNotFoundError("The command does not exist.")
	if get_execution(command_id) is not None:
		raise ExecutionAlreadyExistsError("This command has already been executed.")

	guard_result = evaluate_execution_eligibility(command_id)
	if guard_result.status != "EXECUTION_ELIGIBLE":
		raise ExecutionBlockedError(guard_result)

	summary = get_command_summary(command_id)
	parameters = summary.parameters if summary is not None else {}
	gateway = get_device_gateway()
	if gateway.mode == "simulated":
		sync_simulated_gateway_from_db(command.target)

	try:
		actuation = gateway.execute_action(
			command_id=command_id,
			device_id=command.target,
			action=command.action,
			parameters=parameters,
		)
	except DeviceGatewayError as error:
		record_execution_failed(
			command_id,
			operator_id,
			reason_code=f"GATEWAY_{error.code}",
			reason=error.message,
		)
		raise ExecutionGatewayError(f"GATEWAY_{error.code}", error.message) from error

	state_timestamp = _fresh_utc_timestamp(command.target)
	persisted_state = record_heartbeat(
		DeviceState(
			device_id=command.target,
			connected=actuation.connected,
			temperature=actuation.temperature,
			motor_running=actuation.motor_running,
			emergency_stop=actuation.emergency_stop,
			timestamp=state_timestamp,
		),
		provenance="OPERATOR_REPORTED",
		reporter_operator_id=operator_id,
	)

	executed_at = datetime.now(timezone.utc)
	execution_record = ExecutionRecord(
		command_id=command_id,
		gateway_mode=actuation.gateway_mode,
		status="EXECUTED",
		result={
			"action": actuation.action,
			"target": actuation.device_id,
			"gateway_mode": actuation.gateway_mode,
			"acknowledged": str(actuation.acknowledged).lower(),
			"motor_running": str(actuation.motor_running).lower(),
			"temperature": f"{actuation.temperature:.2f}",
			"message": actuation.message,
			"physical_command_sent": "true" if actuation.gateway_mode == "nodemcu_http" else "false",
		},
		executed_at=executed_at,
	)
	audit_event = build_execution_succeeded_event(
		command_id,
		operator_id,
		gateway_mode=actuation.gateway_mode,
		message=actuation.message,
		timestamp=executed_at,
	)
	try:
		saved = save_execution(execution_record, audit_event)
	except ExecutionRepositoryError as error:
		raise ExecutionAlreadyExistsError(
			"This command has already been executed."
		) from error

	logger.info(
		"Command executed on device gateway.",
		extra={
			"event": "execution_completed",
			"command_id": str(command_id),
			"device_id": command.target,
			"action": actuation.action,
			"gateway_mode": actuation.gateway_mode,
			"motor_running": actuation.motor_running,
			"temperature": actuation.temperature,
		},
	)
	return ExecutionResponse(
		command_id=saved.command_id,
		gateway_mode=saved.gateway_mode,
		status=saved.status,
		result=saved.result,
		executed_at=saved.executed_at,
		device_state=persisted_state,
	)


def simulate_device_fault(
	device_id: str,
	preset: SimulationFaultPreset,
	operator_id: UUID,
) -> PersistedDeviceState:
	gateway = get_device_gateway()
	if gateway.mode == "simulated":
		sync_simulated_gateway_from_db(device_id)
	snapshot = gateway.apply_fault_preset(device_id, preset)
	state_timestamp = _fresh_utc_timestamp(device_id)
	return record_heartbeat(
		DeviceState(
			device_id=device_id,
			connected=snapshot.connected,
			temperature=snapshot.temperature,
			motor_running=snapshot.motor_running,
			emergency_stop=snapshot.emergency_stop,
			timestamp=state_timestamp,
		),
		provenance="OPERATOR_REPORTED",
		reporter_operator_id=operator_id,
	)
