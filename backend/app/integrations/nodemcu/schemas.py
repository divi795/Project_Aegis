from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class NodeMcuHealthResponse(BaseModel):
	model_config = ConfigDict(extra="ignore")

	status: Literal["online", "offline", "degraded"]
	device_id: str
	firmware_version: str = "1.0.0"
	mode: Literal["simulated", "nodemcu_http"] = "simulated"
	uptime_seconds: float = Field(default=0.0, ge=0.0)


class NodeMcuTelemetrySnapshot(BaseModel):
	model_config = ConfigDict(extra="ignore")

	device_id: str
	connected: bool
	temperature: float
	motor_running: bool
	emergency_stop: bool
	timestamp: datetime
	source: str = "nodemcu"


class NodeMcuActuationRequest(BaseModel):
	model_config = ConfigDict(extra="forbid")

	command_id: UUID
	device_id: str = Field(min_length=1)
	action: str = Field(min_length=1)
	parameters: dict[str, Any] = Field(default_factory=dict)
	issued_at: datetime


class NodeMcuActuationResponse(BaseModel):
	model_config = ConfigDict(extra="ignore")

	command_id: UUID
	device_id: str
	action: str
	acknowledged: bool
	connected: bool
	temperature: float
	motor_running: bool
	emergency_stop: bool
	executed_at: datetime
	gateway_mode: Literal["simulated", "nodemcu_http"]
	message: str
