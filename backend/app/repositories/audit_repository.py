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
		return [
			AuditEventRecord(
				event_id=UUID(row["event_id"]),
				command_id=UUID(row["command_id"]),
				event_type=row["event_type"],
				timestamp=datetime.fromisoformat(row["event_timestamp"]),
				actor_id=row["actor_id"],
				decision=row["decision"],
				reason_code=row["reason_code"],
				reason=row["reason"],
			)
			for row in rows
		]
	finally:
		connection.close()
