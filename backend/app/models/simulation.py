from dataclasses import dataclass
from datetime import datetime
from typing import Literal
from uuid import UUID

SimulationStatus = Literal["SIMULATED"]


@dataclass(frozen=True)
class SimulationRecord:
	command_id: UUID
	status: SimulationStatus
	result: dict[str, str]
	simulated_at: datetime
