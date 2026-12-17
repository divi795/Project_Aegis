from datetime import datetime
import sqlite3
from uuid import UUID

from app.db.session import get_connection
from app.models.audit_event import AuditEventRecord


def insert_events(
	connection: sqlite3.Connection,
	events: list[AuditEventRecord],
) -> None:
	for event in events:
		connection.execute(
			"""
			INSERT INTO audit_events (
				event_id,
				command_id,
				event_type,
				event_timestamp,
				actor_id,
				decision,
				reason_code,
				reason
			) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
			""",
			(
				str(event.event_id),
				str(event.command_id),
				event.event_type,
				event.timestamp.isoformat(),
				event.actor_id,
				event.decision,
				event.reason_code,
				event.reason,
			),
		)


def append_events(events: list[AuditEventRecord]) -> None:
	connection = get_connection()
	try:
		with connection:
			insert_events(connection, events)
	finally:
		connection.close()


def _event_from_row(row: sqlite3.Row) -> AuditEventRecord:
	return AuditEventRecord(
		event_id=UUID(row["event_id"]),
		command_id=UUID(row["command_id"]),
		event_type=row["event_type"],
		timestamp=datetime.fromisoformat(row["event_timestamp"]),
		actor_id=row["actor_id"],
		decision=row["decision"],
		reason_code=row["reason_code"],
		reason=row["reason"],
	)


def get_events_for_command(command_id: UUID) -> list[AuditEventRecord]:
	connection = get_connection()
	try:
		rows = connection.execute(
			"""
			SELECT
				event_id,
				command_id,
				event_type,
				event_timestamp,
				actor_id,
				decision,
				reason_code,
				reason
			FROM audit_events
			WHERE command_id = ?
			ORDER BY event_timestamp ASC, rowid ASC
			""",
			(str(command_id),),
		).fetchall()
		return [_event_from_row(row) for row in rows]
	finally:
		connection.close()


def list_recent_audit_events(
	*,
	command_id: UUID | None = None,
	decision: str | None = None,
	limit: int = 100,
	offset: int = 0,
) -> list[AuditEventRecord]:
	connection = get_connection()
	try:
		clauses: list[str] = []
		params: list[object] = []
		if command_id is not None:
			clauses.append("command_id = ?")
			params.append(str(command_id))
		if decision is not None:
			clauses.append("decision = ?")
			params.append(decision)
		where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
		params.extend([limit, offset])
		rows = connection.execute(
			f"""
			SELECT
				event_id,
				command_id,
				event_type,
				event_timestamp,
				actor_id,
				decision,
				reason_code,
				reason
			FROM audit_events
			{where_sql}
			ORDER BY event_timestamp DESC, rowid DESC
			LIMIT ? OFFSET ?
			""",
			params,
		).fetchall()
		return [_event_from_row(row) for row in rows]
	finally:
		connection.close()
