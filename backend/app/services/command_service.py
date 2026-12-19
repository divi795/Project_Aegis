from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

from app.core.config import get_command_settings
from app.models.command import CommandRecord
from app.repositories.command_repository import (
	get_command_summary,
	list_command_summaries,
	save_command,
)
from app.schemas.command import (
	CommandDecision,
	CommandRequest,
	CommandSummaryResponse,
)
from app.services.audit_service import build_command_events
from app.services.decision_service import evaluate_command


def register_command_with_decision(
	command: CommandRequest,
) -> tuple[UUID, CommandDecision]:
	command_id = uuid4()
	decision = evaluate_command(command)
	audit_events = build_command_events(command_id, command.requested_by, decision)
	created_at = datetime.now(timezone.utc)
	expires_at = (
		created_at + timedelta(seconds=get_command_settings().review_expiry_seconds)
		if decision.decision == "REVIEW"
		else None
	)
	save_command(
		CommandRecord(
			command_id=command_id,
			status=decision.decision,
			action=command.action,
			target=command.target,
		),
		audit_events,
		agent_id=command.agent_id,
		requested_by=command.requested_by,
		parameters=command.parameters,
		reason_code=decision.reason_code,
		reason=decision.reason,
		created_at=created_at,
		expires_at=expires_at,
	)
	return command_id, decision


def register_command(command: CommandRequest) -> UUID:
	command_id, _ = register_command_with_decision(command)
	return command_id


def get_command_details(command_id: UUID) -> CommandSummaryResponse | None:
	return get_command_summary(command_id)


def list_commands(
	*,
	status_filter: str | None = None,
	limit: int = 100,
	offset: int = 0,
) -> list[CommandSummaryResponse]:
	return list_command_summaries(
		status_filter=status_filter,
		limit=limit,
		offset=offset,
	)
