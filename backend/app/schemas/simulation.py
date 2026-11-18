from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class SimulationResponse(BaseModel):
	model_config = ConfigDict(from_attributes=True)

	command_id: UUID
	status: Literal["SIMULATED"]
	result: dict[str, str]
	simulated_at: datetime
