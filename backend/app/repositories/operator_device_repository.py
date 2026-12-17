import sqlite3
from datetime import datetime, timezone
from typing import Literal
from uuid import UUID

from app.db.session import get_connection
from app.models.operator_device import OperatorDeviceAssignmentRecord

OperatorDeviceRepositoryErrorCode = Literal[
	"OPERATOR_NOT_FOUND",
	"INVALID_DEVICE_ID",
]


class OperatorDeviceRepositoryError(Exception):
	def __init__(self, code: OperatorDeviceRepositoryErrorCode) -> None:
		self.code = code
		super().__init__(code)


def _validate_device_id(device_id: str) -> str:
	if (
		not isinstance(device_id, str)
		or not device_id
		or device_id != device_id.strip()
		or "*" in device_id
	):
		raise OperatorDeviceRepositoryError("INVALID_DEVICE_ID")
	return device_id


def assign_device_to_operator(
	operator_id: UUID,
	device_id: str,
	*,
	now: datetime | None = None,
) -> OperatorDeviceAssignmentRecord:
	device_id = _validate_device_id(device_id)
	assigned_at = now or datetime.now(timezone.utc)
	if assigned_at.tzinfo is None or assigned_at.utcoffset() is None:
		raise ValueError("Assignment timestamp must include a timezone.")
	assigned_at = assigned_at.astimezone(timezone.utc)

	connection = get_connection()
	try:
		connection.execute("BEGIN IMMEDIATE")
		operator = connection.execute(
			"SELECT 1 FROM operator_accounts WHERE operator_id = ?",
			(str(operator_id),),
		).fetchone()
		if operator is None:
			raise OperatorDeviceRepositoryError("OPERATOR_NOT_FOUND")
		connection.execute(
			"""
			INSERT INTO operator_device_assignments (
				operator_id, device_id, assigned_at
			) VALUES (?, ?, ?)
			ON CONFLICT(operator_id, device_id) DO NOTHING
			""",
			(str(operator_id), device_id, assigned_at.isoformat()),
		)
		connection.commit()
		row = connection.execute(
			"""
			SELECT assigned_at FROM operator_device_assignments
			WHERE operator_id = ? AND device_id = ?
			""",
			(str(operator_id), device_id),
		).fetchone()
		return OperatorDeviceAssignmentRecord(
			operator_id=operator_id,
			device_id=device_id,
			assigned_at=datetime.fromisoformat(row["assigned_at"]),
		)
	except sqlite3.IntegrityError as error:
		connection.rollback()
		if "operator_device_assignments.device_id" in str(error):
			raise OperatorDeviceRepositoryError("INVALID_DEVICE_ID") from error
		raise
	except Exception:
		connection.rollback()
		raise
	finally:
		connection.close()


def revoke_device_from_operator(operator_id: UUID, device_id: str) -> bool:
	device_id = _validate_device_id(device_id)
	connection = get_connection()
	try:
		connection.execute("BEGIN IMMEDIATE")
		operator = connection.execute(
			"SELECT 1 FROM operator_accounts WHERE operator_id = ?",
			(str(operator_id),),
		).fetchone()
		if operator is None:
			raise OperatorDeviceRepositoryError("OPERATOR_NOT_FOUND")
		deleted = connection.execute(
			"""
			DELETE FROM operator_device_assignments
			WHERE operator_id = ? AND device_id = ?
			""",
			(str(operator_id), device_id),
		)
		connection.commit()
		return deleted.rowcount > 0
	except Exception:
		connection.rollback()
		raise
	finally:
		connection.close()


def is_device_assigned_to_operator(operator_id: UUID, device_id: str) -> bool:
	device_id = _validate_device_id(device_id)
	connection = get_connection()
	try:
		row = connection.execute(
			"""
			SELECT 1 FROM operator_device_assignments
			WHERE operator_id = ? AND device_id = ?
			""",
			(str(operator_id), device_id),
		).fetchone()
		return row is not None
	finally:
		connection.close()


def get_operator_device_assignments(
	operator_id: UUID,
) -> tuple[OperatorDeviceAssignmentRecord, ...]:
	connection = get_connection()
	try:
		rows = connection.execute(
			"""
			SELECT device_id, assigned_at FROM operator_device_assignments
			WHERE operator_id = ? ORDER BY device_id
			""",
			(str(operator_id),),
		).fetchall()
		return tuple(
			OperatorDeviceAssignmentRecord(
				operator_id=operator_id,
				device_id=row["device_id"],
				assigned_at=datetime.fromisoformat(row["assigned_at"]),
			)
			for row in rows
		)
	finally:
		connection.close()


def is_registered_device(device_id: str) -> bool:
	"""Return True if device_id is assigned to an operator or has persisted device state."""
	try:
		validated = _validate_device_id(device_id)
	except OperatorDeviceRepositoryError:
		return False

	connection = get_connection()
	try:
		row = connection.execute(
			"""
			SELECT 1 FROM operator_device_assignments WHERE device_id = ?
			UNION
			SELECT 1 FROM device_states WHERE device_id = ?
			LIMIT 1
			""",
			(validated, validated),
		).fetchone()
		return row is not None
	finally:
		connection.close()