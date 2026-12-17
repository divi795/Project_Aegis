import json
from dataclasses import dataclass
from datetime import datetime
from typing import Literal
from uuid import UUID

from app.db.session import get_connection
from app.models.audit_event import AuditEventRecord
from app.repositories.audit_repository import insert_events

ExecutionStatus = Literal["EXECUTED", "FAILED"]


@dataclass(frozen=True)
class ExecutionRecord:
	command_id: UUID
	gateway_mode: Literal["simulated", "nodemcu_http"]
	status: ExecutionStatus
	result: dict[str, str]
	executed_at: datetime


class ExecutionRepositoryError(Exception):
	def __init__(self, code: str) -> None:
		self.code = code
		super().__init__(code)


def get_execution(command_id: UUID) -> ExecutionRecord | None:
	connection = get_connection()
	try:
		row = connection.execute(
			"""
			SELECT command_id, gateway_mode, status, result_json, executed_at
			FROM execution_results
			WHERE command_id = ?
			""",
			(str(command_id),),
		).fetchone()
		if row is None:
			return None
		return ExecutionRecord(
			command_id=UUID(row["command_id"]),
			gateway_mode=row["gateway_mode"],
			status=row["status"],
			result=json.loads(row["result_json"]),
			executed_at=datetime.fromisoformat(row["executed_at"]),
		)
	finally:
		connection.close()


def save_execution(
	execution: ExecutionRecord,
	audit_event: AuditEventRecord,
) -> ExecutionRecord:
	connection = get_connection()
	try:
		connection.execute("BEGIN IMMEDIATE")
		existing = connection.execute(
			"SELECT 1 FROM execution_results WHERE command_id = ?",
			(str(execution.command_id),),
		).fetchone()
		if existing is not None:
			raise ExecutionRepositoryError("EXECUTION_ALREADY_EXISTS")

		connection.execute(
			"""
			INSERT INTO execution_results (
				command_id, gateway_mode, status, result_json, executed_at
			) VALUES (?, ?, ?, ?, ?)
			""",
			(
				str(execution.command_id),
				execution.gateway_mode,
				execution.status,
				json.dumps(execution.result, sort_keys=True),
				execution.executed_at.isoformat(),
			),
		)
		insert_events(connection, [audit_event])
		connection.commit()
		return execution
	except Exception:
		connection.rollback()
		raise
	finally:
		connection.close()
