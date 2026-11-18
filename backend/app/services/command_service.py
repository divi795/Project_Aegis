from uuid import UUID, uuid4

from app.models.command import CommandRecord
from app.repositories.command_repository import save_command
from app.schemas.command import CommandRequest
from app.services.audit_service import build_command_events
from app.services.decision_service import evaluate_command


def register_command(command: CommandRequest) -> UUID:
	command_id = uuid4()
	decision = evaluate_command(command)
	audit_events = build_command_events(command_id, command.requested_by, decision)
	save_command(
		CommandRecord(
			command_id=command_id,
			status=decision.decision,
			action=command.action,
			target=command.target,
		),
		audit_events,
	)
	return command_id
