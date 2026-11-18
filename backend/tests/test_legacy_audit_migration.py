import os
import sqlite3
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch
from uuid import UUID, uuid4

from app.db.session import get_connection
from app.models.audit_event import AuditEventRecord
from app.repositories.audit_repository import append_events, get_events_for_command


COMMAND_ID = "00000000-0000-0000-0000-000000000101"
EVENT_ID = "00000000-0000-0000-0000-000000000102"


class LegacyAuditMigrationTests(unittest.TestCase):
	def setUp(self) -> None:
		self._temporary_directory = tempfile.TemporaryDirectory()
		self.database_path = Path(self._temporary_directory.name) / "legacy-audit.sqlite3"
		self._database_environment = patch.dict(
			os.environ,
			{"AEGIS_DATABASE_PATH": str(self.database_path)},
		)
		self._database_environment.start()
		self._create_legacy_database()

	def tearDown(self) -> None:
		self._database_environment.stop()
		self._temporary_directory.cleanup()

	def _create_legacy_database(self) -> None:
		connection = sqlite3.connect(self.database_path)
		try:
			connection.executescript(
				"""
				CREATE TABLE commands (
					command_id TEXT PRIMARY KEY,
					status TEXT NOT NULL,
					action TEXT NOT NULL,
					target TEXT NOT NULL
				);
				CREATE TABLE audit_events (
					event_id TEXT PRIMARY KEY,
					command_id TEXT NOT NULL REFERENCES commands(command_id),
					event_type TEXT NOT NULL CHECK (
						event_type IN (
							'COMMAND_RECEIVED', 'COMMAND_DECISION',
							'APPROVAL_GRANTED', 'APPROVAL_REJECTED'
						)
					),
					event_timestamp TEXT NOT NULL,
					actor_id TEXT,
					decision TEXT,
					reason_code TEXT,
					reason TEXT
				);
				CREATE INDEX idx_audit_events_command_timestamp
					ON audit_events (command_id, event_timestamp);
				CREATE TRIGGER audit_events_prevent_update
				BEFORE UPDATE ON audit_events
				BEGIN
					SELECT RAISE(ABORT, 'audit events are append-only');
				END;
				CREATE TRIGGER audit_events_prevent_delete
				BEFORE DELETE ON audit_events
				BEGIN
					SELECT RAISE(ABORT, 'audit events are append-only');
				END;
				INSERT INTO commands VALUES (
					'00000000-0000-0000-0000-000000000101', 'APPROVED', 'start', 'motor-01'
				);
				INSERT INTO audit_events VALUES (
					'00000000-0000-0000-0000-000000000102',
					'00000000-0000-0000-0000-000000000101',
					'COMMAND_RECEIVED', '2026-11-14T10:00:00+00:00',
					'legacy-operator', NULL, NULL, 'legacy event'
				);
				"""
			)
			connection.commit()
		finally:
			connection.close()

	def _audit_schema_objects(
		self,
		connection: sqlite3.Connection,
	) -> dict[tuple[str, str], str]:
		rows = connection.execute(
			"""
			SELECT type, name, sql FROM sqlite_master
			WHERE name IN (
				'audit_events', 'audit_events_command_timestamp',
				'idx_audit_events_command_timestamp',
				'audit_events_prevent_update', 'audit_events_prevent_delete'
			)
			"""
		).fetchall()
		return {(row["type"], row["name"]): row["sql"] for row in rows}

	def test_failure_rolls_back_original_schema_records_and_guards_then_retry_succeeds(self) -> None:
		connection = sqlite3.connect(self.database_path)
		connection.row_factory = sqlite3.Row
		try:
			original_objects = self._audit_schema_objects(connection)
			original_event = connection.execute(
				"SELECT * FROM audit_events WHERE event_id = ?",
				(EVENT_ID,),
			).fetchone()
			self.assertIn(("trigger", "audit_events_prevent_update"), original_objects)
			self.assertIn(("trigger", "audit_events_prevent_delete"), original_objects)
			self.assertIn(("index", "idx_audit_events_command_timestamp"), original_objects)
		finally:
			connection.close()

		with patch(
			"app.db.session._copy_legacy_audit_events",
			side_effect=sqlite3.OperationalError("injected migration failure"),
		):
			with self.assertRaisesRegex(sqlite3.OperationalError, "injected migration failure"):
				get_connection()

		connection = sqlite3.connect(self.database_path)
		connection.row_factory = sqlite3.Row
		try:
			self.assertEqual(self._audit_schema_objects(connection), original_objects)
			preserved_event = connection.execute(
				"SELECT * FROM audit_events WHERE event_id = ?",
				(EVENT_ID,),
			).fetchone()
			self.assertEqual(dict(preserved_event), dict(original_event))
			self.assertIsNone(
				connection.execute(
					"SELECT 1 FROM sqlite_master WHERE type = 'table' "
					"AND name = 'audit_events_legacy'"
				).fetchone()
			)
			for statement in (
				"UPDATE audit_events SET reason = 'changed'",
				"DELETE FROM audit_events",
			):
				with self.subTest(statement=statement):
					with self.assertRaises(sqlite3.IntegrityError):
						connection.execute(statement)
		finally:
			connection.close()

		connection = get_connection()
		connection.close()
		new_command_id = UUID(COMMAND_ID)
		append_events(
			[
				AuditEventRecord(
					event_id=uuid4(),
					command_id=new_command_id,
					event_type="SIMULATION_COMPLETED",
					timestamp=datetime.now(timezone.utc),
					reason_code="SIMULATION_COMPLETED",
					reason="Retry migration append test.",
				)
			]
		)

		events = get_events_for_command(new_command_id)
		self.assertEqual(
			[event.event_type for event in events],
			["COMMAND_RECEIVED", "SIMULATION_COMPLETED"],
		)


if __name__ == "__main__":
	unittest.main()