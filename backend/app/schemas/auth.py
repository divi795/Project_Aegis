from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from app.models.operator import OperatorRole


class AccessTokenResponse(BaseModel):
	access_token: str
	token_type: Literal["bearer"]


class CurrentOperatorResponse(BaseModel):
	model_config = ConfigDict(extra="forbid")

	operator_id: UUID
	username: str
	is_active: bool
	roles: list[OperatorRole]