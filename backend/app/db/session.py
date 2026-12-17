import os
import sqlite3
from pathlib import Path

from app.db.migrations import apply_migrations

DEFAULT_DATABASE_PATH = Path(__file__).resolve().parents[2] / "project_aegis.sqlite3"


def _create_audit_guards(connection: sqlite3.Connection) -> None:
	connection.execute(
		"""
		CREATE INDEX IF NOT EXISTS idx_audit_events_command_timestamp
		ON audit_events (command_id, event_timestamp)
		"""
	)
	connection.execute(
		"""
		CREATE TRIGGER IF NOT EXISTS audit_events_prevent_update
		BEFORE UPDATE ON audit_events
		BEGIN
			SELECT RAISE(ABORT, 'audit events are append-only');
		END
		"""
	)
	connection.execute(
		"""
		CREATE TRIGGER IF NOT EXISTS audit_events_prevent_delete
		BEFORE DELETE ON audit_events
		BEGIN
			SELECT RAISE(ABORT, 'audit events are append-only');
		END
		"""
	)


def _copy_legacy_audit_events(connection: sqlite3.Connection) -> None:
	connection.execute(
		"""
		INSERT INTO audit_events (
			event_id, command_id, event_type, event_timestamp,
			actor_id, decision, reason_code, reason
		)
		SELECT
			event_id, command_id, event_type, event_timestamp,
			actor_id, decision, reason_code, reason
		FROM audit_events_legacy
		"""
	)


def _is_legacy_audit_schema(connection: sqlite3.Connection) -> bool:
	audit_schema = connection.execute(
		"SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'audit_events'"
	).fetchone()
	if audit_schema is None:
		return False
	schema_sql = audit_schema["sql"]
	return any(
		event_type not in schema_sql
		for event_type in (
			"SIMULATION_COMPLETED",
			"EXECUTION_SUCCEEDED",
			"EXECUTION_FAILED",
		)
	)


def _rebuild_legacy_audit_events(connection: sqlite3.Connection) -> bool:
	if not _is_legacy_audit_schema(connection):
		return False

	connection.execute("BEGIN IMMEDIATE")
	try:
		if not _is_legacy_audit_schema(connection):
			connection.rollback()
			return False

		connection.execute("DROP TRIGGER IF EXISTS audit_events_prevent_update")
		connection.execute("DROP TRIGGER IF EXISTS audit_events_prevent_delete")
		connection.execute("DROP INDEX IF EXISTS idx_audit_events_command_timestamp")
		connection.execute("ALTER TABLE audit_events RENAME TO audit_events_legacy")
		connection.execute(
			"""
			CREATE TABLE audit_events (
				event_id TEXT PRIMARY KEY,
				command_id TEXT NOT NULL REFERENCES commands(command_id),
				event_type TEXT NOT NULL CHECK (
					event_type IN (
						'COMMAND_RECEIVED',
						'COMMAND_DECISION',
						'APPROVAL_GRANTED',
						'APPROVAL_REJECTED',
						'SIMULATION_COMPLETED',
						'EXECUTION_SUCCEEDED',
						'EXECUTION_FAILED'
					)
				),
				event_timestamp TEXT NOT NULL,
				actor_id TEXT,
				decision TEXT CHECK (
					decision IS NULL OR decision IN (
						'ALLOW', 'DENY', 'REVIEW', 'APPROVE', 'REJECT'
					)
				),
				reason_code TEXT,
				reason TEXT
			)
			"""
		)
		_copy_legacy_audit_events(connection)
		connection.execute("DROP TABLE audit_events_legacy")
		_create_audit_guards(connection)
		connection.commit()
		return True
	except Exception:
		connection.rollback()
		raise


def _ensure_audit_guards(connection: sqlite3.Connection) -> None:
	objects = {
		(row["type"], row["name"])
		for row in connection.execute(
			"""
			SELECT type, name FROM sqlite_master
			WHERE name IN (
				'idx_audit_events_command_timestamp',
				'audit_events_prevent_update',
				'audit_events_prevent_delete'
			)
			"""
		)
	}
	if len(objects) == 3:
		return

	connection.execute("BEGIN IMMEDIATE")
	try:
		_create_audit_guards(connection)
		connection.commit()
	except Exception:
		connection.rollback()
		raise


def get_connection() -> sqlite3.Connection:
	database_path = Path(os.environ.get("AEGIS_DATABASE_PATH", DEFAULT_DATABASE_PATH))
	database_path.parent.mkdir(parents=True, exist_ok=True)
	connection = sqlite3.connect(database_path, timeout=10)
	connection.row_factory = sqlite3.Row
	connection.execute("PRAGMA foreign_keys = ON")
	connection.executescript(
		"""
		CREATE TABLE IF NOT EXISTS commands (
			command_id TEXT PRIMARY KEY,
			status TEXT NOT NULL CHECK (
				status IN ('ALLOW', 'DENY', 'REVIEW', 'APPROVED', 'REJECTED')
			),
			action TEXT NOT NULL,
			target TEXT NOT NULL
		);

		CREATE TABLE IF NOT EXISTS device_states (
			device_id TEXT PRIMARY KEY,
			connected INTEGER NOT NULL CHECK (connected IN (0, 1)),
			temperature REAL NOT NULL CHECK (temperature >= -40 AND temperature <= 150),
			motor_running INTEGER NOT NULL CHECK (motor_running IN (0, 1)),
			emergency_stop INTEGER NOT NULL CHECK (emergency_stop IN (0, 1)),
			timestamp TEXT NOT NULL
		);

		CREATE TABLE IF NOT EXISTS approvals (
			command_id TEXT PRIMARY KEY REFERENCES commands(command_id),
			decision TEXT NOT NULL CHECK (decision IN ('APPROVE', 'REJECT')),
			operator_id TEXT NOT NULL,
			decided_at TEXT NOT NULL,
			reason TEXT NOT NULL CHECK (length(trim(reason)) > 0)
		);

		CREATE TABLE IF NOT EXISTS simulation_results (
			command_id TEXT PRIMARY KEY REFERENCES commands(command_id),
			status TEXT NOT NULL CHECK (status = 'SIMULATED'),
			result_json TEXT NOT NULL,
			simulated_at TEXT NOT NULL
		);

		CREATE TABLE IF NOT EXISTS command_metadata (
			command_id TEXT PRIMARY KEY REFERENCES commands(command_id),
			agent_id TEXT NOT NULL,
			requested_by TEXT NOT NULL,
			parameters_json TEXT NOT NULL,
			reason_code TEXT NOT NULL,
			reason TEXT NOT NULL,
			created_at TEXT NOT NULL,
			expires_at TEXT
		);

		CREATE TABLE IF NOT EXISTS execution_results (
			command_id TEXT PRIMARY KEY REFERENCES commands(command_id),
			gateway_mode TEXT NOT NULL,
			status TEXT NOT NULL CHECK (status IN ('EXECUTED', 'FAILED')),
			result_json TEXT NOT NULL,
			executed_at TEXT NOT NULL
		);

		CREATE TABLE IF NOT EXISTS audit_events (
			event_id TEXT PRIMARY KEY,
			command_id TEXT NOT NULL REFERENCES commands(command_id),
			event_type TEXT NOT NULL CHECK (
				event_type IN (
					'COMMAND_RECEIVED',
					'COMMAND_DECISION',
					'APPROVAL_GRANTED',
					'APPROVAL_REJECTED',
					'SIMULATION_COMPLETED',
					'EXECUTION_SUCCEEDED',
					'EXECUTION_FAILED'
				)
			),
			event_timestamp TEXT NOT NULL,
			actor_id TEXT,
			decision TEXT CHECK (
				decision IS NULL OR decision IN ('ALLOW', 'DENY', 'REVIEW', 'APPROVE', 'REJECT')
			),
			reason_code TEXT,
			reason TEXT
		);

		"""
	)
	command_columns = {
		row["name"] for row in connection.execute("PRAGMA table_info(commands)")
	}
	if "action" not in command_columns:
		connection.execute(
			"ALTER TABLE commands ADD COLUMN action TEXT NOT NULL DEFAULT ''"
		)
	if "target" not in command_columns:
		connection.execute(
			"ALTER TABLE commands ADD COLUMN target TEXT NOT NULL DEFAULT ''"
		)
	metadata_columns = {
		row["name"] for row in connection.execute("PRAGMA table_info(command_metadata)")
	}
	if "expires_at" not in metadata_columns:
		connection.execute(
			"ALTER TABLE command_metadata ADD COLUMN expires_at TEXT"
		)
	try:
		if not _rebuild_legacy_audit_events(connection):
			_ensure_audit_guards(connection)
		connection.commit()
		apply_migrations(connection)
		return connection
	except Exception:
		connection.rollback()
		connection.close()
		raise
