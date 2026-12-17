import json
from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from app.db.session import get_connection
from app.models.audit_event import AuditEventRecord
from app.models.command import CommandRecord
from app.repositories.audit_repository import insert_events
from app.schemas.command import CommandSummaryResponse


def save_command(
	command: CommandRecord,
	audit_events: list[AuditEventRecord],
	*,
	agent_id: str | None = None,
	requested_by: str | None = None,
	parameters: dict[str, Any] | None = None,
	reason_code: str | None = None,
	reason: str | None = None,
	created_at: datetime | None = None,
	expires_at: datetime | None = None,
) -> None:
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
			if (
				agent_id is not None
				and requested_by is not None
				and reason_code is not None
				and reason is not None
			):
				connection.execute(
					"""
					INSERT INTO command_metadata (
						command_id, agent_id, requested_by, parameters_json,
						reason_code, reason, created_at, expires_at
					) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
					""",
					(
						str(command.command_id),
						agent_id,
						requested_by,
						json.dumps(parameters or {}, sort_keys=True),
						reason_code,
						reason,
						(created_at or datetime.now(timezone.utc)).isoformat(),
						expires_at.isoformat() if expires_at is not None else None,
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


def _summary_from_row(row) -> CommandSummaryResponse:
	return CommandSummaryResponse(
		command_id=UUID(row["command_id"]),
		status=row["status"],
		action=row["action"],
		target=row["target"],
		agent_id=row["agent_id"],
		requested_by=row["requested_by"],
		parameters=json.loads(row["parameters_json"]) if row["parameters_json"] else {},
		reason_code=row["reason_code"],
		reason=row["reason"],
		created_at=(
			datetime.fromisoformat(row["created_at"]) if row["created_at"] else None
		),
		expires_at=(
			datetime.fromisoformat(row["expires_at"]) if row["expires_at"] else None
		),
		approval_decision=row["approval_decision"],
		approval_operator_id=row["approval_operator_id"],
		approval_reason=row["approval_reason"],
		decided_at=(
			datetime.fromisoformat(row["decided_at"]) if row["decided_at"] else None
		),
		simulation_status=row["simulation_status"],
		simulated_at=(
			datetime.fromisoformat(row["simulated_at"]) if row["simulated_at"] else None
		),
		execution_status=row["execution_status"],
		execution_gateway_mode=row["execution_gateway_mode"],
		executed_at=(
			datetime.fromisoformat(row["executed_at"]) if row["executed_at"] else None
		),
	)


_SUMMARY_SELECT = """
SELECT
	c.command_id,
	c.status,
	c.action,
	c.target,
	m.agent_id,
	m.requested_by,
	m.parameters_json,
	m.reason_code,
	m.reason,
	m.created_at,
	m.expires_at,
	a.decision AS approval_decision,
	a.operator_id AS approval_operator_id,
	a.reason AS approval_reason,
	a.decided_at,
	s.status AS simulation_status,
	s.simulated_at,
	e.status AS execution_status,
	e.gateway_mode AS execution_gateway_mode,
	e.executed_at
FROM commands c
LEFT JOIN command_metadata m ON m.command_id = c.command_id
LEFT JOIN approvals a ON a.command_id = c.command_id
LEFT JOIN simulation_results s ON s.command_id = c.command_id
LEFT JOIN execution_results e ON e.command_id = c.command_id
"""


def get_command_summary(command_id: UUID) -> CommandSummaryResponse | None:
	connection = get_connection()
	try:
		row = connection.execute(
			f"{_SUMMARY_SELECT} WHERE c.command_id = ?",
			(str(command_id),),
		).fetchone()
		return None if row is None else _summary_from_row(row)
	finally:
		connection.close()


def list_command_summaries(
	*,
	status_filter: str | None = None,
	limit: int = 100,
	offset: int = 0,
) -> list[CommandSummaryResponse]:
	connection = get_connection()
	try:
		query = _SUMMARY_SELECT
		params: list[object] = []
		if status_filter:
			query += " WHERE c.status = ?"
			params.append(status_filter)
		query += " ORDER BY COALESCE(m.created_at, '') DESC, c.rowid DESC LIMIT ? OFFSET ?"
		params.extend([limit, offset])
		rows = connection.execute(query, params).fetchall()
		return [_summary_from_row(row) for row in rows]
	finally:
		connection.close()
