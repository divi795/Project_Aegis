from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from app.integrations.device_gateway import SimulationFaultPreset
from app.schemas.device_state import PersistedDeviceState


class ExecutionResponse(BaseModel):
	model_config = ConfigDict(from_attributes=True)

	command_id: UUID
	gateway_mode: Literal["simulated", "nodemcu_http"]
	status: Literal["EXECUTED", "FAILED"]
	result: dict[str, str]
	executed_at: datetime
	device_state: PersistedDeviceState | None = None


class FaultSimulationRequest(BaseModel):
	model_config = ConfigDict(extra="forbid")

	preset: SimulationFaultPreset


class DeviceSummaryResponse(BaseModel):
	device_id: str
	assigned_at: datetime
	state: PersistedDeviceState | None = None
