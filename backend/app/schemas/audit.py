from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class AuditEventResponse(BaseModel):
	model_config = ConfigDict(from_attributes=True)

	event_id: UUID
	command_id: UUID
	event_type: Literal[
		"COMMAND_RECEIVED",
		"COMMAND_DECISION",
		"APPROVAL_GRANTED",
		"APPROVAL_REJECTED",
		"SIMULATION_COMPLETED",
		"EXECUTION_SUCCEEDED",
		"EXECUTION_FAILED",
	]
	timestamp: datetime
	actor_id: str | None
	decision: Literal["ALLOW", "DENY", "REVIEW", "APPROVE", "REJECT"] | None
	reason_code: str | None
	reason: str | None
