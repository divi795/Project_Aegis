import sqlite3
import unicodedata
from datetime import datetime, timezone
from typing import Literal
from uuid import UUID, uuid4

from app.db.session import get_connection
from app.models.operator import (
	OperatorAccountRecord,
	OperatorRole,
	OperatorRoleRecord,
)

OperatorRepositoryErrorCode = Literal[
	"OPERATOR_NOT_FOUND",
	"USERNAME_ALREADY_EXISTS",
	"INVALID_PASSWORD_HASH",
	"INVALID_ROLE",
]

VALID_OPERATOR_ROLES = frozenset(
	{"requester", "approver", "simulator", "auditor", "operator_admin"}
)


class OperatorRepositoryError(Exception):
	def __init__(self, code: OperatorRepositoryErrorCode) -> None:
		self.code = code
		super().__init__(code)


def normalize_username(username: str) -> str:
	if not isinstance(username, str):
		raise ValueError("Username must be a string.")
	return unicodedata.normalize("NFKC", username).strip().casefold()


def _validate_password_hash(password_hash: str) -> None:
	if (
		not isinstance(password_hash, str)
		or not password_hash.startswith("$argon2id$")
		or len(password_hash) <= len("$argon2id$")
	):
		raise OperatorRepositoryError("INVALID_PASSWORD_HASH")


def _validate_role(role_name: str) -> OperatorRole:
	if role_name not in VALID_OPERATOR_ROLES:
		raise OperatorRepositoryError("INVALID_ROLE")
	return role_name  # type: ignore[return-value]


def _utc_datetime(value: datetime | None) -> datetime:
	result = value or datetime.now(timezone.utc)
	if result.tzinfo is None or result.utcoffset() is None:
		raise ValueError("Timestamps must include a timezone.")
	return result.astimezone(timezone.utc)


def _account_from_row(row: sqlite3.Row) -> OperatorAccountRecord:
	return OperatorAccountRecord(
		operator_id=UUID(row["operator_id"]),
		username=row["username"],
		password_hash=row["password_hash"],
		is_active=bool(row["is_active"]),
		created_at=datetime.fromisoformat(row["created_at"]),
		updated_at=datetime.fromisoformat(row["updated_at"]),
	)


def create_operator_account(
	username: str,
	password_hash: str,
	*,
	roles: tuple[str, ...] = (),
	operator_id: UUID | None = None,
	is_active: bool = True,
	now: datetime | None = None,
) -> OperatorAccountRecord:
	normalized_username = normalize_username(username)
	if not normalized_username:
		raise ValueError("Username must not be blank.")
	_validate_password_hash(password_hash)
	validated_roles = tuple(sorted({_validate_role(role) for role in roles}))
	operator_id = operator_id or uuid4()
	timestamp = _utc_datetime(now).isoformat()
	account = OperatorAccountRecord(
		operator_id=operator_id,
		username=normalized_username,
		password_hash=password_hash,
		is_active=is_active,
		created_at=datetime.fromisoformat(timestamp),
		updated_at=datetime.fromisoformat(timestamp),
	)

	connection = get_connection()
	try:
		connection.execute("BEGIN IMMEDIATE")
		connection.execute(
			"""
			INSERT INTO operator_accounts (
				operator_id, username, password_hash, is_active, created_at, updated_at
			) VALUES (?, ?, ?, ?, ?, ?)
			""",
			(
				str(account.operator_id),
				account.username,
				account.password_hash,
				int(account.is_active),
				account.created_at.isoformat(),
				account.updated_at.isoformat(),
			),
		)
		connection.executemany(
			"INSERT INTO operator_roles (operator_id, role_name) VALUES (?, ?)",
			[(str(operator_id), role) for role in validated_roles],
		)
		connection.commit()
		return account
	except sqlite3.IntegrityError as error:
		connection.rollback()
		if "operator_accounts.username" in str(error):
			raise OperatorRepositoryError("USERNAME_ALREADY_EXISTS") from error
		raise
	except Exception:
		connection.rollback()
		raise
	finally:
		connection.close()


def get_operator_account(operator_id: UUID) -> OperatorAccountRecord | None:
	connection = get_connection()
	try:
		row = connection.execute(
			"SELECT * FROM operator_accounts WHERE operator_id = ?",
			(str(operator_id),),
		).fetchone()
		return None if row is None else _account_from_row(row)
	finally:
		connection.close()


def get_operator_account_by_username(username: str) -> OperatorAccountRecord | None:
	normalized_username = normalize_username(username)
	connection = get_connection()
	try:
		row = connection.execute(
			"SELECT * FROM operator_accounts WHERE username = ?",
			(normalized_username,),
		).fetchone()
		return None if row is None else _account_from_row(row)
	finally:
		connection.close()


def set_operator_active(
	operator_id: UUID,
	is_active: bool,
	*,
	now: datetime | None = None,
) -> OperatorAccountRecord:
	connection = get_connection()
	try:
		updated = connection.execute(
			"""
			UPDATE operator_accounts SET is_active = ?, updated_at = ?
			WHERE operator_id = ?
			""",
			(
				int(is_active),
				_utc_datetime(now).isoformat(),
				str(operator_id),
			),
		)
		if updated.rowcount != 1:
			connection.rollback()
			raise OperatorRepositoryError("OPERATOR_NOT_FOUND")
		connection.commit()
		row = connection.execute(
			"SELECT * FROM operator_accounts WHERE operator_id = ?",
			(str(operator_id),),
		).fetchone()
		return _account_from_row(row)
	finally:
		connection.close()


def assign_operator_role(
	operator_id: UUID,
	role_name: str,
	*,
	now: datetime | None = None,
) -> OperatorRoleRecord:
	role = _validate_role(role_name)
	connection = get_connection()
	try:
		connection.execute("BEGIN IMMEDIATE")
		updated = connection.execute(
			"UPDATE operator_accounts SET updated_at = ? WHERE operator_id = ?",
			(_utc_datetime(now).isoformat(), str(operator_id)),
		)
		if updated.rowcount != 1:
			raise OperatorRepositoryError("OPERATOR_NOT_FOUND")
		connection.execute(
			"""
			INSERT INTO operator_roles (operator_id, role_name) VALUES (?, ?)
			ON CONFLICT(operator_id, role_name) DO NOTHING
			""",
			(str(operator_id), role),
		)
		connection.commit()
		return OperatorRoleRecord(operator_id=operator_id, role_name=role)
	except Exception:
		connection.rollback()
		raise
	finally:
		connection.close()


def remove_operator_role(operator_id: UUID, role_name: str) -> None:
	role = _validate_role(role_name)
	connection = get_connection()
	try:
		connection.execute("BEGIN IMMEDIATE")
		account = connection.execute(
			"SELECT 1 FROM operator_accounts WHERE operator_id = ?",
			(str(operator_id),),
		).fetchone()
		if account is None:
			raise OperatorRepositoryError("OPERATOR_NOT_FOUND")
		connection.execute(
			"DELETE FROM operator_roles WHERE operator_id = ? AND role_name = ?",
			(str(operator_id), role),
		)
		connection.execute(
			"UPDATE operator_accounts SET updated_at = ? WHERE operator_id = ?",
			(datetime.now(timezone.utc).isoformat(), str(operator_id)),
		)
		connection.commit()
	except Exception:
		connection.rollback()
		raise
	finally:
		connection.close()


def get_operator_roles(operator_id: UUID) -> tuple[OperatorRoleRecord, ...]:
	connection = get_connection()
	try:
		account = connection.execute(
			"SELECT 1 FROM operator_accounts WHERE operator_id = ?",
			(str(operator_id),),
		).fetchone()
		if account is None:
			raise OperatorRepositoryError("OPERATOR_NOT_FOUND")
		rows = connection.execute(
			"""
			SELECT role_name FROM operator_roles
			WHERE operator_id = ? ORDER BY role_name
			""",
			(str(operator_id),),
		).fetchall()
		return tuple(
			OperatorRoleRecord(
				operator_id=operator_id,
				role_name=_validate_role(row["role_name"]),
			)
			for row in rows
		)
	finally:
		connection.close()


def list_operator_accounts() -> tuple[OperatorAccountRecord, ...]:
	connection = get_connection()
	try:
		rows = connection.execute(
			"SELECT * FROM operator_accounts ORDER BY username ASC"
		).fetchall()
		return tuple(_account_from_row(row) for row in rows)
	finally:
		connection.close()