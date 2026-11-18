import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app.db.session import get_connection


class OperatorAccountMigrationTests(unittest.TestCase):
	def setUp(self) -> None:
		self._temporary_directory = tempfile.TemporaryDirectory()
		self._database_environment = patch.dict(
			os.environ,
			{
				"AEGIS_DATABASE_PATH": str(
					Path(self._temporary_directory.name) / "migration.sqlite3"
				)
			},
		)
		self._database_environment.start()

	def tearDown(self) -> None:
		self._database_environment.stop()
		self._temporary_directory.cleanup()

	def test_operator_migration_is_versioned_and_idempotent(self) -> None:
		for _ in range(2):
			connection = get_connection()
			try:
				versions = connection.execute(
					"SELECT version FROM schema_migrations ORDER BY version"
				).fetchall()
				self.assertEqual([row["version"] for row in versions], [1, 2, 3])
				account_table = connection.execute(
					"SELECT 1 FROM sqlite_master WHERE type = 'table' "
					"AND name = 'operator_accounts'"
				).fetchone()
				roles_table = connection.execute(
					"SELECT 1 FROM sqlite_master WHERE type = 'table' "
					"AND name = 'operator_roles'"
				).fetchone()
				self.assertIsNotNone(account_table)
				self.assertIsNotNone(roles_table)
				assignment_table = connection.execute(
					"SELECT 1 FROM sqlite_master WHERE type = 'table' "
					"AND name = 'operator_device_assignments'"
				).fetchone()
				self.assertIsNotNone(assignment_table)
				telemetry_audit_table = connection.execute(
					"SELECT 1 FROM sqlite_master WHERE type = 'table' "
					"AND name = 'telemetry_audit_events'"
				).fetchone()
				self.assertIsNotNone(telemetry_audit_table)
				foreign_keys = connection.execute(
					"PRAGMA foreign_key_list(operator_roles)"
				).fetchall()
				self.assertEqual(foreign_keys[0]["table"], "operator_accounts")
			finally:
				connection.close()

	def test_migration_preserves_existing_command_approval_and_audit_rows(self) -> None:
		connection = get_connection()
		try:
			connection.execute(
				"INSERT INTO commands VALUES (?, ?, ?, ?)",
				("command-1", "APPROVED", "start", "motor-01"),
			)
			connection.execute(
				"INSERT INTO approvals VALUES (?, ?, ?, ?, ?)",
				(
					"command-1",
					"APPROVE",
					"legacy-operator",
					"2026-11-12T10:00:00+00:00",
					"Legacy approval",
				),
			)
			connection.execute(
				"""
				INSERT INTO audit_events VALUES (?, ?, ?, ?, ?, ?, ?, ?)
				""",
				(
					"event-1",
					"command-1",
					"COMMAND_RECEIVED",
					"2026-11-12T10:00:00+00:00",
					"legacy-requester",
					None,
					None,
					None,
				),
			)
			connection.commit()
			connection.execute("DROP TABLE schema_migrations")
			connection.commit()
		finally:
			connection.close()

		connection = get_connection()
		try:
			command = connection.execute(
				"SELECT * FROM commands WHERE command_id = 'command-1'"
			).fetchone()
			approval = connection.execute(
				"SELECT * FROM approvals WHERE command_id = 'command-1'"
			).fetchone()
			event = connection.execute(
				"SELECT * FROM audit_events WHERE event_id = 'event-1'"
			).fetchone()
			self.assertEqual(command["status"], "APPROVED")
			self.assertEqual(approval["operator_id"], "legacy-operator")
			self.assertEqual(event["actor_id"], "legacy-requester")
			self.assertEqual(
				connection.execute("SELECT COUNT(*) FROM schema_migrations").fetchone()[0],
				3,
			)
		finally:
			connection.close()

	def test_telemetry_provenance_migration_classifies_legacy_rows_without_changing_values(self) -> None:
		connection = get_connection()
		try:
			connection.execute(
				"""
				INSERT INTO device_states (
					device_id, connected, temperature, motor_running,
					emergency_stop, timestamp
				) VALUES (?, ?, ?, ?, ?, ?)
				""",
				(
					"legacy-device",
					1,
					37.5,
					0,
					1,
					"2026-11-14T12:00:00+00:00",
				),
			)
			connection.commit()
			connection.execute("DROP TABLE telemetry_audit_events")
			connection.execute(
				"""
				CREATE TABLE device_states_v2 (
					device_id TEXT PRIMARY KEY,
					connected INTEGER NOT NULL CHECK (connected IN (0, 1)),
					temperature REAL NOT NULL CHECK (temperature >= -40 AND temperature <= 150),
					motor_running INTEGER NOT NULL CHECK (motor_running IN (0, 1)),
					emergency_stop INTEGER NOT NULL CHECK (emergency_stop IN (0, 1)),
					timestamp TEXT NOT NULL
				)
				"""
			)
			connection.execute(
				"""
				INSERT INTO device_states_v2 (
					device_id, connected, temperature, motor_running,
					emergency_stop, timestamp
				)
				SELECT device_id, connected, temperature, motor_running,
					emergency_stop, timestamp
				FROM device_states
				"""
			)
			connection.execute("DROP TABLE device_states")
			connection.execute("ALTER TABLE device_states_v2 RENAME TO device_states")
			connection.execute("DELETE FROM schema_migrations WHERE version = 3")
			connection.commit()
		finally:
			connection.close()

		connection = get_connection()
		try:
			row = connection.execute(
				"SELECT * FROM device_states WHERE device_id = ?",
				("legacy-device",),
			).fetchone()
			self.assertEqual(row["connected"], 1)
			self.assertEqual(row["temperature"], 37.5)
			self.assertEqual(row["motor_running"], 0)
			self.assertEqual(row["emergency_stop"], 1)
			self.assertEqual(row["timestamp"], "2026-11-14T12:00:00+00:00")
			self.assertEqual(row["provenance"], "LEGACY_UNVERIFIED")
			self.assertIsNone(row["reporter_operator_id"])

			audits = connection.execute(
				"SELECT * FROM telemetry_audit_events WHERE device_id = ?",
				("legacy-device",),
			).fetchall()
			self.assertEqual(len(audits), 1)
			self.assertEqual(audits[0]["provenance"], "LEGACY_UNVERIFIED")
			self.assertIsNone(audits[0]["reporter_operator_id"])
			self.assertEqual(audits[0]["device_timestamp"], "2026-11-14T12:00:00+00:00")
		finally:
			connection.close()

	def test_migration_v2_to_v3_resumption_and_idempotent_backfill(self) -> None:
		connection = get_connection()
		try:
			connection.execute(
				"""
				INSERT INTO device_states (
					device_id, connected, temperature, motor_running, emergency_stop, timestamp
				) VALUES (?, 1, 25.0, 0, 0, ?)
				""",
				("resumed-device", "2026-11-15T08:00:00+00:00"),
			)
			connection.commit()
			connection.execute("DELETE FROM schema_migrations WHERE version = 3")
			connection.execute("DROP TABLE telemetry_audit_events")
			connection.execute(
				"""
				CREATE TABLE device_states_tmp (
					device_id TEXT PRIMARY KEY,
					connected INTEGER NOT NULL,
					temperature REAL NOT NULL,
					motor_running INTEGER NOT NULL,
					emergency_stop INTEGER NOT NULL,
					timestamp TEXT NOT NULL
				)
				"""
			)
			connection.execute(
				"INSERT INTO device_states_tmp SELECT device_id, connected, temperature, motor_running, emergency_stop, timestamp FROM device_states"
			)
			connection.execute("DROP TABLE device_states")
			connection.execute("ALTER TABLE device_states_tmp RENAME TO device_states")
			connection.commit()
		finally:
			connection.close()

		for _ in range(2):
			connection = get_connection()
			try:
				versions = [
					r["version"]
					for r in connection.execute(
						"SELECT version FROM schema_migrations ORDER BY version"
					).fetchall()
				]
				self.assertEqual(versions, [1, 2, 3])
				audits = connection.execute(
					"SELECT * FROM telemetry_audit_events WHERE device_id = ?",
					("resumed-device",),
				).fetchall()
				self.assertEqual(len(audits), 1)
				self.assertEqual(audits[0]["provenance"], "LEGACY_UNVERIFIED")
			finally:
				connection.close()

	def test_telemetry_audit_immutability_triggers(self) -> None:
		connection = get_connection()
		try:
			connection.execute(
				"""
				INSERT INTO telemetry_audit_events (
					event_id, device_id, provenance, reporter_operator_id, received_at, device_timestamp
				) VALUES ('test-eid', 'dev-imm', 'LEGACY_UNVERIFIED', NULL, '2026-11-15T10:00:00', '2026-11-15T10:00:00')
				"""
			)
			connection.commit()

			with self.assertRaises(sqlite3.IntegrityError):
				connection.execute("UPDATE telemetry_audit_events SET provenance = 'OPERATOR_REPORTED' WHERE event_id = 'test-eid'")

			with self.assertRaises(sqlite3.IntegrityError):
				connection.execute("DELETE FROM telemetry_audit_events WHERE event_id = 'test-eid'")
		finally:
			connection.close()

	def test_migration_v3_rollback_on_failure_preserves_pre_migration_state(self) -> None:
		connection = get_connection()
		try:
			connection.execute(
				"""
				INSERT INTO device_states (
					device_id, connected, temperature, motor_running, emergency_stop, timestamp
				) VALUES (?, 1, 25.0, 0, 0, ?)
				""",
				("rollback-device", "2026-11-15T09:00:00+00:00"),
			)
			connection.commit()
			connection.execute("DELETE FROM schema_migrations WHERE version = 3")
			connection.execute("DROP TABLE telemetry_audit_events")
			connection.execute(
				"""
				CREATE TABLE device_states_tmp (
					device_id TEXT PRIMARY KEY,
					connected INTEGER NOT NULL,
					temperature REAL NOT NULL,
					motor_running INTEGER NOT NULL,
					emergency_stop INTEGER NOT NULL,
					timestamp TEXT NOT NULL
				)
				"""
			)
			connection.execute(
				"INSERT INTO device_states_tmp SELECT device_id, connected, temperature, motor_running, emergency_stop, timestamp FROM device_states"
			)
			connection.execute("DROP TABLE device_states")
			connection.execute("ALTER TABLE device_states_tmp RENAME TO device_states")
			connection.commit()
		finally:
			connection.close()

		with patch("app.db.migrations.uuid4", side_effect=sqlite3.OperationalError("injected migration v3 failure")):
			with self.assertRaises(sqlite3.OperationalError) as ctx:
				get_connection()
			self.assertIn("injected migration v3 failure", str(ctx.exception))

		# Verify no partial schema or audit changes remain
		test_db_path = Path(self._temporary_directory.name) / "migration.sqlite3"
		raw_conn = sqlite3.connect(test_db_path)
		raw_conn.row_factory = sqlite3.Row
		try:
			versions = [r["version"] for r in raw_conn.execute("SELECT version FROM schema_migrations ORDER BY version").fetchall()]
			self.assertEqual(versions, [1, 2])
			audit_table = raw_conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'telemetry_audit_events'").fetchone()
			self.assertIsNone(audit_table)
			columns = {r["name"] for r in raw_conn.execute("PRAGMA table_info(device_states)").fetchall()}
			self.assertNotIn("provenance", columns)
			self.assertNotIn("reporter_operator_id", columns)
		finally:
			raw_conn.close()

		# Re-run migration without failure and verify it applies cleanly
		clean_conn = get_connection()
		try:
			versions = [r["version"] for r in clean_conn.execute("SELECT version FROM schema_migrations ORDER BY version").fetchall()]
			self.assertEqual(versions, [1, 2, 3])
			audits = clean_conn.execute("SELECT * FROM telemetry_audit_events WHERE device_id = 'rollback-device'").fetchall()
			self.assertEqual(len(audits), 1)
			self.assertEqual(audits[0]["provenance"], "LEGACY_UNVERIFIED")
		finally:
			clean_conn.close()


if __name__ == "__main__":
	unittest.main()