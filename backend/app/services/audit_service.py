from datetime import datetime, timezone
from uuid import UUID, uuid4

from app.models.approval import ApprovalRecord
from app.models.audit_event import AuditEventRecord, AuditEventType
from app.models.simulation import SimulationRecord
from app.repositories.audit_repository import (
	append_events,
	get_events_for_command,
	list_recent_audit_events,
)
from app.schemas.command import CommandDecision


class AuditHistoryNotFoundError(Exception):
	pass


def _create_event(
	command_id: UUID,
	event_type: AuditEventType,
	*,
	actor_id: str | None = None,
	decision: str | None = None,
	reason_code: str | None = None,
	reason: str | None = None,
	timestamp: datetime | None = None,
) -> AuditEventRecord:
	return AuditEventRecord(
		event_id=uuid4(),
		command_id=command_id,
		event_type=event_type,
		timestamp=timestamp or datetime.now(timezone.utc),
		actor_id=actor_id,
		decision=decision,
		reason_code=reason_code,
		reason=reason,
	)


def build_command_events(
	command_id: UUID,
	requested_by: str,
	decision: CommandDecision,
) -> list[AuditEventRecord]:
	return [
		_create_event(
			command_id,
			"COMMAND_RECEIVED",
			actor_id=requested_by,
		),
		_create_event(
			command_id,
			"COMMAND_DECISION",
			decision=decision.decision,
			reason_code=decision.reason_code,
			reason=decision.reason,
		),
	]


def build_approval_event(approval: ApprovalRecord) -> AuditEventRecord:
	is_approval = approval.decision == "APPROVE"
	return _create_event(
		approval.command_id,
		"APPROVAL_GRANTED" if is_approval else "APPROVAL_REJECTED",
		actor_id=approval.operator_id,
		decision=approval.decision,
		reason_code=("OPERATOR_APPROVED" if is_approval else "OPERATOR_REJECTED"),
		reason=approval.reason,
		timestamp=approval.decided_at,
	)


def record_review_expired(
	command_id: UUID,
	operator_id: str,
) -> None:
	append_events(
		[
			_create_event(
				command_id,
				"COMMAND_DECISION",
				actor_id=operator_id,
				decision="DENY",
				reason_code="COMMAND_REVIEW_EXPIRED",
				reason="Operator review window expired before a decision was recorded.",
			)
		]
	)


def record_safety_block(
	command_id: UUID,
	reason_code: str,
	reason: str,
) -> None:
	append_events(
		[
			_create_event(
				command_id,
				"COMMAND_DECISION",
				decision="DENY",
				reason_code=f"SAFETY_GATE_{reason_code}",
				reason=f"Safety guard blocked execution eligibility: {reason}",
			)
		]
	)


def record_fsm_decision(
	command_id: UUID,
	*,
	allowed: bool,
	reason_code: str,
	reason: str,
) -> None:
	append_events(
		[
			_create_event(
				command_id,
				"COMMAND_DECISION",
				decision="ALLOW" if allowed else "DENY",
				reason_code=reason_code,
				reason=reason,
			)
		]
	)


def build_simulation_event(simulation: SimulationRecord) -> AuditEventRecord:
	return _create_event(
		simulation.command_id,
		"SIMULATION_COMPLETED",
		reason_code="SIMULATION_COMPLETED",
		reason="Deterministic simulation completed; no physical command was sent.",
		timestamp=simulation.simulated_at,
	)


def build_execution_succeeded_event(
	command_id: UUID,
	operator_id: UUID,
	*,
	gateway_mode: str,
	message: str,
	timestamp: datetime | None = None,
) -> AuditEventRecord:
	return _create_event(
		command_id,
		"EXECUTION_SUCCEEDED",
		actor_id=str(operator_id),
		decision="ALLOW",
		reason_code="EXECUTION_COMPLETED",
		reason=f"[{gateway_mode}] {message}",
		timestamp=timestamp,
	)


def record_execution_failed(
	command_id: UUID,
	operator_id: UUID,
	*,
	reason_code: str,
	reason: str,
) -> None:
	append_events(
		[
			_create_event(
				command_id,
				"EXECUTION_FAILED",
				actor_id=str(operator_id),
				decision="DENY",
				reason_code=reason_code,
				reason=reason,
			)
		]
	)


def get_command_audit_history(command_id: UUID) -> list[AuditEventRecord]:
	events = get_events_for_command(command_id)
	if not events:
		raise AuditHistoryNotFoundError("No audit history exists for this command.")
	return events


def list_audit_events(
	*,
	command_id: UUID | None = None,
	decision: str | None = None,
	limit: int = 100,
	offset: int = 0,
) -> list[AuditEventRecord]:
	return list_recent_audit_events(
		command_id=command_id,
		decision=decision,
		limit=limit,
		offset=offset,
	)
