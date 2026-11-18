from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class ApprovalSubmission(BaseModel):
	model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

	decision: Literal["APPROVE", "REJECT"]
	operator_id: str = Field(min_length=1)
	reason: str = Field(min_length=1)


class ApprovalResponse(BaseModel):
	model_config = ConfigDict(from_attributes=True)

	command_id: UUID
	decision: Literal["APPROVE", "REJECT"]
	operator_id: str
	decided_at: datetime
	reason: str
