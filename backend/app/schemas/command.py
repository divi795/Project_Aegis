from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class CommandRequest(BaseModel):
	model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

	agent_id: str = Field(min_length=1)
	action: str = Field(min_length=1)
	target: str = Field(min_length=1)
	parameters: dict[str, Any]
	requested_by: str = Field(min_length=1)


class CommandReceivedResponse(BaseModel):
	command_id: UUID
	status: Literal["RECEIVED"]
	message: str


class CommandDecision(BaseModel):
	decision: Literal["ALLOW", "DENY", "REVIEW"]
	reason_code: Literal[
		"READ_ONLY_ACTION_APPROVED",
		"STATE_CHANGE_REQUIRES_REVIEW",
		"UNKNOWN_OR_UNSUPPORTED_ACTION",
	]
	reason: str = Field(min_length=1)
