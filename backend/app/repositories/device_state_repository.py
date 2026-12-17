from datetime import datetime, timezone
from typing import Literal
from uuid import UUID, uuid4

from app.db.session import get_connection
from app.models.telemetry_audit_event import TelemetryAuditEventRecord
from app.repositories.telemetry_audit_repository import insert_telemetry_audit_event
from app.schemas.device_state import DeviceState, PersistedDeviceState, TelemetryProvenance


class DeviceStateRepositoryError(Exception):
	code: Literal["STATE_TIMESTAMP_NOT_NEWER", "STATE_TIMESTAMP_IN_FUTURE"]

	def __init__(
		self,
		code: Literal["STATE_TIMESTAMP_NOT_NEWER", "STATE_TIMESTAMP_IN_FUTURE"],
	) -> None:
		self.code = code
		super().__init__(code)


def _utc_now() -> datetime:
	return datetime.now(timezone.utc)


def save_device_state(
	state: DeviceState,
	provenance: TelemetryProvenance,
	reporter_operator_id: UUID | None = None,
) -> PersistedDeviceState:
	if provenance == "OPERATOR_REPORTED":
		if reporter_operator_id is None or not isinstance(reporter_operator_id, UUID):
			raise ValueError(
				"OPERATOR_REPORTED provenance requires a valid reporter_operator_id UUID."
			)
	elif reporter_operator_id is not None:
		raise ValueError(
			f"{provenance} provenance must not have a reporter_operator_id."
		)

	connection = get_connection()
	try:
		connection.execute("BEGIN IMMEDIATE")
		server_time = _utc_now()
		if server_time.tzinfo is None or server_time.utcoffset() is None:
			raise ValueError("Server clock must return a timezone-aware timestamp.")
		server_time = server_time.astimezone(timezone.utc)
		if state.timestamp > server_time:
			raise DeviceStateRepositoryError("STATE_TIMESTAMP_IN_FUTURE")

		current = connection.execute(
			"SELECT timestamp FROM device_states WHERE device_id = ?",
			(state.device_id,),
		).fetchone()
		if current is not None:
			current_timestamp = datetime.fromisoformat(current["timestamp"])
			if state.timestamp <= current_timestamp:
				raise DeviceStateRepositoryError("STATE_TIMESTAMP_NOT_NEWER")

		connection.execute(
			"""
			INSERT INTO device_states (
				device_id,
				connected,
				temperature,
				motor_running,
				emergency_stop,
				timestamp,
				provenance,
				reporter_operator_id
			) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
			ON CONFLICT(device_id) DO UPDATE SET
				connected = excluded.connected,
				temperature = excluded.temperature,
				motor_running = excluded.motor_running,
				emergency_stop = excluded.emergency_stop,
				timestamp = excluded.timestamp,
				provenance = excluded.provenance,
				reporter_operator_id = excluded.reporter_operator_id
			""",
			(
				state.device_id,
				int(state.connected),
				state.temperature,
				int(state.motor_running),
				int(state.emergency_stop),
				state.timestamp.isoformat(),
				provenance,
				None if reporter_operator_id is None else str(reporter_operator_id),
			),
		)

		audit_event = TelemetryAuditEventRecord(
			event_id=uuid4(),
			device_id=state.device_id,
			provenance=provenance,
			reporter_operator_id=reporter_operator_id,
			received_at=server_time,
			device_timestamp=state.timestamp,
		)
		insert_telemetry_audit_event(connection, audit_event)

		connection.commit()
		return PersistedDeviceState(
			device_id=state.device_id,
			connected=state.connected,
			temperature=state.temperature,
			motor_running=state.motor_running,
			emergency_stop=state.emergency_stop,
			timestamp=state.timestamp,
			provenance=provenance,
			reporter_operator_id=reporter_operator_id,
		)
	except Exception:
		connection.rollback()
		raise
	finally:
		connection.close()


def get_latest_device_state(device_id: str) -> PersistedDeviceState | None:
	connection = get_connection()
	try:
		row = connection.execute(
			"""
			SELECT
				device_id,
				connected,
				temperature,
				motor_running,
				emergency_stop,
				timestamp,
				provenance,
				reporter_operator_id
			FROM device_states
			WHERE device_id = ?
			""",
			(device_id,),
		).fetchone()
		if row is None:
			return None
		return PersistedDeviceState(
			device_id=row["device_id"],
			connected=bool(row["connected"]),
			temperature=row["temperature"],
			motor_running=bool(row["motor_running"]),
			emergency_stop=bool(row["emergency_stop"]),
			timestamp=datetime.fromisoformat(row["timestamp"]),
			provenance=row["provenance"],
			reporter_operator_id=(
				None
				if row["reporter_operator_id"] is None
				else UUID(row["reporter_operator_id"])
			),
		)
	finally:
		connection.close()


def list_all_device_states() -> list[PersistedDeviceState]:
	connection = get_connection()
	try:
		rows = connection.execute(
			"""
			SELECT
				device_id,
				connected,
				temperature,
				motor_running,
				emergency_stop,
				timestamp,
				provenance,
				reporter_operator_id
			FROM device_states
			ORDER BY device_id ASC
			"""
		).fetchall()
		return [
			PersistedDeviceState(
				device_id=row["device_id"],
				connected=bool(row["connected"]),
				temperature=row["temperature"],
				motor_running=bool(row["motor_running"]),
				emergency_stop=bool(row["emergency_stop"]),
				timestamp=datetime.fromisoformat(row["timestamp"]),
				provenance=row["provenance"],
				reporter_operator_id=(
					None
					if row["reporter_operator_id"] is None
					else UUID(row["reporter_operator_id"])
				),
			)
			for row in rows
		]
	finally:
		connection.close()
