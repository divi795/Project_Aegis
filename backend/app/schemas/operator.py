from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.models.operator import OperatorRole


class OperatorCreateRequest(BaseModel):
	model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

	username: str = Field(min_length=1)
	password: str = Field(min_length=6)
	roles: list[OperatorRole] = Field(min_length=1)


class OperatorStatusUpdateRequest(BaseModel):
	model_config = ConfigDict(extra="forbid")

	is_active: bool


class OperatorDeviceAssignRequest(BaseModel):
	model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

	device_id: str = Field(min_length=1)


class OperatorResponse(BaseModel):
	operator_id: UUID
	username: str
	is_active: bool
	roles: list[OperatorRole]
	assigned_devices: list[str]
	created_at: datetime
	updated_at: datetime
