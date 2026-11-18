from dataclasses import dataclass
from datetime import datetime
from typing import Literal
from uuid import UUID

ApprovalDecision = Literal["APPROVE", "REJECT"]


@dataclass(frozen=True)
class ApprovalRecord:
	command_id: UUID
	decision: ApprovalDecision
	operator_id: str
	decided_at: datetime
	reason: str
