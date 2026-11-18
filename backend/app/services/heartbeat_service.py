from uuid import UUID

from app.repositories.device_state_repository import (
	get_latest_device_state,
	save_device_state,
)
from app.schemas.device_state import (
	DeviceState,
	PersistedDeviceState,
	TelemetryProvenance,
)


def record_heartbeat(
	state: DeviceState,
	provenance: TelemetryProvenance,
	reporter_operator_id: UUID | None = None,
) -> PersistedDeviceState:
	"""Persist a validated state; repository ordering makes it the latest heartbeat."""
	return save_device_state(
		state,
		provenance=provenance,
		reporter_operator_id=reporter_operator_id,
	)


def get_latest_heartbeat(device_id: str) -> PersistedDeviceState | None:
	"""Return the latest persisted state used as the device heartbeat."""
	return get_latest_device_state(device_id)

