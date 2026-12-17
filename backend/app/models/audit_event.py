from dataclasses import dataclass
from datetime import datetime
from typing import Literal
from uuid import UUID

AuditEventType = Literal[
	"COMMAND_RECEIVED",
	"COMMAND_DECISION",
	"APPROVAL_GRANTED",
	"APPROVAL_REJECTED",
	"SIMULATION_COMPLETED",
	"EXECUTION_SUCCEEDED",
	"EXECUTION_FAILED",
]
AuditDecision = Literal["ALLOW", "DENY", "REVIEW", "APPROVE", "REJECT"] | None


@dataclass(frozen=True)
class AuditEventRecord:
	event_id: UUID
	command_id: UUID
	event_type: AuditEventType
	timestamp: datetime
	actor_id: str | None = None
	decision: AuditDecision = None
	reason_code: str | None = None
	reason: str | None = None
