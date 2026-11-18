from datetime import datetime, timezone
from typing import Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StrictBool, StrictStr, field_validator

TelemetryProvenance = Literal[
	"OPERATOR_REPORTED",
	"DEVICE_AUTHENTICATED",
	"LEGACY_UNVERIFIED",
]


class DeviceState(BaseModel):
	model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

	device_id: StrictStr = Field(min_length=1)
	connected: StrictBool
	temperature: float = Field(
		strict=True,
		allow_inf_nan=False,
		ge=-40.0,
		le=150.0,
		description="Device temperature in degrees Celsius.",
	)
	motor_running: StrictBool
	emergency_stop: StrictBool
	timestamp: AwareDatetime

	@field_validator("timestamp")
	@classmethod
	def normalize_timestamp_to_utc(cls, value: datetime) -> datetime:
		return value.astimezone(timezone.utc)


class PersistedDeviceState(DeviceState):
	provenance: TelemetryProvenance
	reporter_operator_id: UUID | None
