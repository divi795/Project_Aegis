import sqlite3
from datetime import datetime, timezone
from uuid import uuid4


def apply_migrations(connection: sqlite3.Connection) -> None:
	"""Apply database migrations sequentially and idempotently."""
	if connection.row_factory is None:
		connection.row_factory = sqlite3.Row

	connection.execute(
		"""
		CREATE TABLE IF NOT EXISTS schema_migrations (
			version INTEGER PRIMARY KEY,
			applied_at TEXT NOT NULL
		)
		"""
	)
	connection.commit()

	# -------------------------------------------------------------------------
	# Migration 1: Operator Accounts and Operator Roles
	# -------------------------------------------------------------------------
	applied_v1 = connection.execute(
		"SELECT 1 FROM schema_migrations WHERE version = 1"
	).fetchone()
	if applied_v1 is None:
		connection.execute("BEGIN IMMEDIATE")
		try:
			applied_v1 = connection.execute(
				"SELECT 1 FROM schema_migrations WHERE version = 1"
			).fetchone()
			if applied_v1 is None:
				connection.execute(
					"""
					CREATE TABLE IF NOT EXISTS operator_accounts (
						operator_id TEXT PRIMARY KEY,
						username TEXT NOT NULL UNIQUE
							CHECK (length(username) > 0 AND username = lower(trim(username))),
						password_hash TEXT NOT NULL
							CHECK (
								length(password_hash) > length('$argon2id$')
								AND password_hash GLOB '$argon2id$*'
							),
						is_active INTEGER NOT NULL CHECK (is_active IN (0, 1)),
						created_at TEXT NOT NULL,
						updated_at TEXT NOT NULL
					)
					"""
				)
				connection.execute(
					"""
					CREATE TABLE IF NOT EXISTS operator_roles (
						operator_id TEXT NOT NULL
							REFERENCES operator_accounts(operator_id) ON DELETE CASCADE,
						role_name TEXT NOT NULL CHECK (
							role_name IN (
								'requester', 'approver', 'simulator',
								'auditor', 'operator_admin'
							)
						),
						PRIMARY KEY (operator_id, role_name)
					)
					"""
				)
				connection.execute(
					"CREATE INDEX IF NOT EXISTS idx_operator_roles_role_name "
					"ON operator_roles (role_name)"
				)
				connection.execute(
					"INSERT INTO schema_migrations (version, applied_at) VALUES (?, ?)",
					(1, datetime.now(timezone.utc).isoformat()),
				)
			connection.commit()
		except Exception:
			connection.rollback()
			raise

	# -------------------------------------------------------------------------
	# Migration 2: Operator Device Assignments
	# -------------------------------------------------------------------------
	applied_v2 = connection.execute(
		"SELECT 1 FROM schema_migrations WHERE version = 2"
	).fetchone()
	if applied_v2 is None:
		connection.execute("BEGIN IMMEDIATE")
		try:
			applied_v2 = connection.execute(
				"SELECT 1 FROM schema_migrations WHERE version = 2"
			).fetchone()
			if applied_v2 is None:
				connection.execute(
					"""
					CREATE TABLE IF NOT EXISTS operator_device_assignments (
						operator_id TEXT NOT NULL
							REFERENCES operator_accounts(operator_id) ON DELETE CASCADE,
						device_id TEXT NOT NULL CHECK (
							length(device_id) > 0
							AND device_id = trim(device_id)
							AND device_id <> '*'
						),
						assigned_at TEXT NOT NULL,
						PRIMARY KEY (operator_id, device_id)
					)
					"""
				)
				connection.execute(
					"CREATE INDEX IF NOT EXISTS idx_operator_device_assignments_device "
					"ON operator_device_assignments (device_id)"
				)
				connection.execute(
					"INSERT INTO schema_migrations (version, applied_at) VALUES (?, ?)",
					(2, datetime.now(timezone.utc).isoformat()),
				)
			connection.commit()
		except Exception:
			connection.rollback()
			raise

	# -------------------------------------------------------------------------
	# Migration 3: Telemetry Provenance and Historical Audit Backfill
	# -------------------------------------------------------------------------
	applied_v3 = connection.execute(
		"SELECT 1 FROM schema_migrations WHERE version = 3"
	).fetchone()
	if applied_v3 is None:
		connection.execute("BEGIN IMMEDIATE")
		try:
			applied_v3 = connection.execute(
				"SELECT 1 FROM schema_migrations WHERE version = 3"
			).fetchone()
			if applied_v3 is None:
				# 1. Enforce strict sequential ordering
				v1_applied = connection.execute(
					"SELECT 1 FROM schema_migrations WHERE version = 1"
				).fetchone()
				v2_applied = connection.execute(
					"SELECT 1 FROM schema_migrations WHERE version = 2"
				).fetchone()
				if v1_applied is None or v2_applied is None:
					raise sqlite3.OperationalError(
						"Migrations v1 and v2 must be applied before migration v3."
					)

				# 2. Add provenance and reporter columns to device_states exactly once
				device_state_columns = {
					row["name"] if isinstance(row, sqlite3.Row) else row[1]
					for row in connection.execute("PRAGMA table_info(device_states)")
				}
				if "provenance" not in device_state_columns:
					connection.execute(
						"""
						ALTER TABLE device_states ADD COLUMN provenance TEXT NOT NULL
						DEFAULT 'LEGACY_UNVERIFIED'
						CHECK (
							provenance IN (
								'OPERATOR_REPORTED',
								'DEVICE_AUTHENTICATED',
								'LEGACY_UNVERIFIED'
							)
						)
						"""
					)
				if "reporter_operator_id" not in device_state_columns:
					connection.execute(
						"ALTER TABLE device_states ADD COLUMN reporter_operator_id TEXT"
					)

				# 3. Create telemetry audit events table and index
				connection.execute(
					"""
					CREATE TABLE IF NOT EXISTS telemetry_audit_events (
						event_id TEXT PRIMARY KEY,
						device_id TEXT NOT NULL,
						provenance TEXT NOT NULL CHECK (
							provenance IN (
								'OPERATOR_REPORTED',
								'DEVICE_AUTHENTICATED',
								'LEGACY_UNVERIFIED'
							)
						),
						reporter_operator_id TEXT,
						received_at TEXT NOT NULL,
						device_timestamp TEXT NOT NULL,
						CHECK (
							(provenance = 'OPERATOR_REPORTED' AND reporter_operator_id IS NOT NULL)
							OR (provenance != 'OPERATOR_REPORTED' AND reporter_operator_id IS NULL)
						)
					)
					"""
				)
				connection.execute(
					"CREATE INDEX IF NOT EXISTS idx_telemetry_audit_device_received "
					"ON telemetry_audit_events (device_id, received_at)"
				)

				# 4. Atomic, idempotent historical backfill of pre-existing device states
				now_iso = datetime.now(timezone.utc).isoformat()
				legacy_states = connection.execute(
					"SELECT device_id, timestamp FROM device_states"
				).fetchall()
				for state_row in legacy_states:
					d_id = state_row[0]
					d_ts = state_row[1]
					already_backfilled = connection.execute(
						"""
						SELECT 1 FROM telemetry_audit_events
						WHERE device_id = ? AND device_timestamp = ? AND provenance = 'LEGACY_UNVERIFIED'
						""",
						(d_id, d_ts),
					).fetchone()
					if already_backfilled is None:
						connection.execute(
							"""
							INSERT INTO telemetry_audit_events (
								event_id,
								device_id,
								provenance,
								reporter_operator_id,
								received_at,
								device_timestamp
							) VALUES (?, ?, 'LEGACY_UNVERIFIED', NULL, ?, ?)
							""",
							(str(uuid4()), d_id, now_iso, d_ts),
						)

				# 5. Create append-only tamper-evident triggers
				connection.execute(
					"""
					CREATE TRIGGER IF NOT EXISTS telemetry_audit_prevent_update
					BEFORE UPDATE ON telemetry_audit_events
					BEGIN
						SELECT RAISE(ABORT, 'telemetry audit events are append-only');
					END
					"""
				)
				connection.execute(
					"""
					CREATE TRIGGER IF NOT EXISTS telemetry_audit_prevent_delete
					BEFORE DELETE ON telemetry_audit_events
					BEGIN
						SELECT RAISE(ABORT, 'telemetry audit events are append-only');
					END
					"""
				)

				# 6. Record version 3 registration
				connection.execute(
					"INSERT INTO schema_migrations (version, applied_at) VALUES (?, ?)",
					(3, now_iso),
				)
			connection.commit()
		except Exception:
			connection.rollback()
			raise
