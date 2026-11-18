from dataclasses import dataclass
from typing import Literal
from uuid import UUID

CommandStatus = Literal["ALLOW", "DENY", "REVIEW", "APPROVED", "REJECTED"]


@dataclass(frozen=True)
class CommandRecord:
	command_id: UUID
	status: CommandStatus
	action: str
	target: str
