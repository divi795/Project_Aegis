from uuid import UUID

from app.db.session import get_connection
from app.models.audit_event import AuditEventRecord
from app.models.command import CommandRecord
from app.repositories.audit_repository import insert_events


def save_command(command: CommandRecord, audit_events: list[AuditEventRecord]) -> None:
	connection = get_connection()
	try:
		with connection:
			connection.execute(
				"INSERT INTO commands (command_id, status, action, target) VALUES (?, ?, ?, ?)",
				(
					str(command.command_id),
					command.status,
					command.action,
					command.target,
				),
			)
			insert_events(connection, audit_events)
	finally:
		connection.close()


def get_command(command_id: UUID) -> CommandRecord | None:
	connection = get_connection()
	try:
		row = connection.execute(
			"SELECT command_id, status, action, target FROM commands WHERE command_id = ?",
			(str(command_id),),
		).fetchone()
		if row is None:
			return None
		return CommandRecord(
			command_id=UUID(row["command_id"]),
			status=row["status"],
			action=row["action"],
			target=row["target"],
		)
	finally:
		connection.close()
