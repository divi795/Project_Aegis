from datetime import datetime, timezone
from uuid import UUID

from app.core.config import get_safety_configuration
from app.repositories.approval_repository import get_decision
from app.repositories.command_repository import get_command, get_command_summary
from app.schemas.safety import (
	ExecutionEligibilityResult,
	SafetyConfiguration,
)
from app.services.audit_service import record_fsm_decision, record_safety_block
from app.services.heartbeat_service import get_latest_heartbeat
from app.services.motor_fsm_service import evaluate_motor_transition
from app.services.safety_service import evaluate_safety


FSM_GOVERNED_TARGETS = frozenset({"motor-01", "pump-02"})


def _blocked(reason_code: str, reason: str) -> ExecutionEligibilityResult:
	return ExecutionEligibilityResult(
		status="BLOCKED",
		reason_code=reason_code,
		reason=reason,
	)


def evaluate_execution_eligibility(
	command_id: UUID,
	safety_configuration: SafetyConfiguration | None = None,
	*,
	now: datetime | None = None,
) -> ExecutionEligibilityResult:
	"""Check approval and the latest persisted device state without executing the command."""
	command = get_command(command_id)
	if command is None:
		return _blocked("COMMAND_NOT_FOUND", "The command does not exist.")

	approval = get_decision(command_id)
	if command.status == "REJECTED" or (
		approval is not None and approval.decision == "REJECT"
	):
		return _blocked("APPROVAL_REJECTED", "The command was rejected by an operator.")

	if command.status == "DENY":
		return _blocked(
			"COMMAND_NOT_APPROVED",
			"The command was denied by policy.",
		)

	if command.status == "REVIEW":
		if approval is not None:
			return _blocked(
				"COMMAND_NOT_APPROVED",
				"A command awaiting review cannot already have an approval record.",
			)
		summary = get_command_summary(command_id)
		if summary is not None and summary.expires_at is not None:
			expires_at = (
				summary.expires_at.replace(tzinfo=timezone.utc)
				if summary.expires_at.tzinfo is None
				else summary.expires_at
			)
			evaluation_time = now or datetime.now(timezone.utc)
			if evaluation_time >= expires_at:
				return _blocked(
					"APPROVAL_EXPIRED",
					"The command review window has expired before operator approval.",
				)
		return _blocked("APPROVAL_PENDING", "The command is awaiting operator approval.")

	if command.status == "ALLOW":
		if approval is not None:
			return _blocked(
				"COMMAND_NOT_APPROVED",
				"An ALLOW command must not have an approval record.",
			)
	elif command.status == "APPROVED":
		if approval is None:
			return _blocked(
				"APPROVAL_RECORD_MISSING",
				"An APPROVE decision record is required for execution eligibility.",
			)
		if approval.decision != "APPROVE":
			return _blocked(
				"APPROVAL_NOT_GRANTED",
				"The recorded approval decision does not grant approval.",
			)
	else:
		return _blocked(
			"COMMAND_NOT_APPROVED",
			"The command is not in an executable policy state.",
		)

	device_state = get_latest_heartbeat(command.target) if command.target else None
	if device_state is not None and device_state.provenance != "OPERATOR_REPORTED":
		reason = (
			f"Telemetry provenance '{device_state.provenance}' is not permitted "
			"for simulation until independently verified."
		)
		record_safety_block(command_id, "UNVERIFIED_TELEMETRY_PROVENANCE", reason)
		return _blocked("SAFETY_GATE_UNVERIFIED_TELEMETRY_PROVENANCE", reason)

	if safety_configuration is None:
		safety_configuration = get_safety_configuration()
	safety_result = evaluate_safety(
		device_state,
		command.action,
		safety_configuration,
		now=now,
	)
	if safety_result.status == "UNSAFE":
		reason_code = f"SAFETY_GATE_{safety_result.reason_code}"
		record_safety_block(command_id, safety_result.reason_code, safety_result.reason)
		return _blocked(reason_code, safety_result.reason)

	if command.target in FSM_GOVERNED_TARGETS and command.action.strip().casefold() != "inspect":
		if device_state is None:
			return _blocked(
				"SAFETY_GATE_DEVICE_STATE_MISSING",
				"A validated device state is required for motor transition checks.",
			)
		transition = evaluate_motor_transition(device_state.motor_running, command.action)
		record_fsm_decision(
			command_id,
			allowed=transition.allowed,
			reason_code=transition.reason_code,
			reason=transition.reason,
		)
		if not transition.allowed:
			return _blocked(transition.reason_code, transition.reason)

	return ExecutionEligibilityResult(
		status="EXECUTION_ELIGIBLE",
		reason_code=safety_result.reason_code,
		reason=(
			"The command passed its policy and approval requirements, and the latest "
			"available device state passed configured safety checks. "
			"No command was executed."
		),
	)
