import sqlite3
from datetime import datetime
from uuid import UUID

from app.db.session import get_connection
from app.models.telemetry_audit_event import TelemetryAuditEventRecord


def insert_telemetry_audit_event(
	connection: sqlite3.Connection,
	event: TelemetryAuditEventRecord,
) -> None:
	connection.execute(
		"""
		INSERT INTO telemetry_audit_events (
			event_id,
			device_id,
			provenance,
			reporter_operator_id,
			received_at,
			device_timestamp
		) VALUES (?, ?, ?, ?, ?, ?)
		""",
		(
			str(event.event_id),
			event.device_id,
			event.provenance,
			None if event.reporter_operator_id is None else str(event.reporter_operator_id),
			event.received_at.isoformat(),
			event.device_timestamp.isoformat(),
		),
	)


def get_telemetry_audit_events(
	device_id: str,
) -> tuple[TelemetryAuditEventRecord, ...]:
	connection = get_connection()
	try:
		rows = connection.execute(
			"""
			SELECT
				event_id, device_id, provenance, reporter_operator_id,
				received_at, device_timestamp
			FROM telemetry_audit_events
			WHERE device_id = ?
			ORDER BY received_at ASC, rowid ASC
			""",
			(device_id,),
		).fetchall()
		return tuple(
			TelemetryAuditEventRecord(
				event_id=UUID(row["event_id"]),
				device_id=row["device_id"],
				provenance=row["provenance"],
				reporter_operator_id=(
					None
					if row["reporter_operator_id"] is None
					else UUID(row["reporter_operator_id"])
				),
				received_at=datetime.fromisoformat(row["received_at"]),
				device_timestamp=datetime.fromisoformat(row["device_timestamp"]),
			)
			for row in rows
		)
	finally:
		connection.close()