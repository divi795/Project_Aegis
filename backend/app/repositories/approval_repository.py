from datetime import datetime, timezone
from typing import Literal
from uuid import UUID

from app.db.session import get_connection
from app.models.approval import ApprovalRecord
from app.models.audit_event import AuditEventRecord
from app.repositories.audit_repository import insert_events

RepositoryErrorCode = Literal[
	"COMMAND_NOT_FOUND",
	"COMMAND_NOT_IN_REVIEW",
	"DECISION_ALREADY_RECORDED",
	"COMMAND_REVIEW_EXPIRED",
]


class ApprovalRepositoryError(Exception):
	def __init__(self, code: RepositoryErrorCode) -> None:
		self.code = code
		super().__init__(code)


def save_decision(
	record: ApprovalRecord,
	audit_event: AuditEventRecord,
) -> ApprovalRecord:
	connection = get_connection()
	try:
		connection.execute("BEGIN IMMEDIATE")
		command = connection.execute(
			"SELECT status FROM commands WHERE command_id = ?",
			(str(record.command_id),),
		).fetchone()
		if command is None:
			raise ApprovalRepositoryError("COMMAND_NOT_FOUND")

		existing_decision = connection.execute(
			"SELECT 1 FROM approvals WHERE command_id = ?",
			(str(record.command_id),),
		).fetchone()
		if existing_decision is not None:
			raise ApprovalRepositoryError("DECISION_ALREADY_RECORDED")
		if command["status"] != "REVIEW":
			raise ApprovalRepositoryError("COMMAND_NOT_IN_REVIEW")

		metadata = connection.execute(
			"SELECT expires_at FROM command_metadata WHERE command_id = ?",
			(str(record.command_id),),
		).fetchone()
		if metadata is not None and metadata["expires_at"] is not None:
			expires_at = datetime.fromisoformat(metadata["expires_at"])
			if expires_at.tzinfo is None:
				expires_at = expires_at.replace(tzinfo=timezone.utc)
			if datetime.now(timezone.utc) >= expires_at:
				raise ApprovalRepositoryError("COMMAND_REVIEW_EXPIRED")

		command_status = "APPROVED" if record.decision == "APPROVE" else "REJECTED"
		updated = connection.execute(
			"UPDATE commands SET status = ? WHERE command_id = ? AND status = 'REVIEW'",
			(command_status, str(record.command_id)),
		)
		if updated.rowcount != 1:
			raise ApprovalRepositoryError("COMMAND_NOT_IN_REVIEW")

		connection.execute(
			"""
			INSERT INTO approvals (command_id, decision, operator_id, decided_at, reason)
			VALUES (?, ?, ?, ?, ?)
			""",
			(
				str(record.command_id),
				record.decision,
				record.operator_id,
				record.decided_at.isoformat(),
				record.reason,
			),
		)
		insert_events(connection, [audit_event])
		connection.commit()
		return record
	except Exception:
		connection.rollback()
		raise
	finally:
		connection.close()


def get_decision(command_id: UUID) -> ApprovalRecord | None:
	connection = get_connection()
	try:
		row = connection.execute(
			"""
			SELECT command_id, decision, operator_id, decided_at, reason
			FROM approvals WHERE command_id = ?
			""",
			(str(command_id),),
		).fetchone()
		if row is None:
			return None
		return ApprovalRecord(
			command_id=UUID(row["command_id"]),
			decision=row["decision"],
			operator_id=row["operator_id"],
			decided_at=datetime.fromisoformat(row["decided_at"]),
			reason=row["reason"],
		)
	finally:
		connection.close()
