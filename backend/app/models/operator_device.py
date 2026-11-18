from dataclasses import dataclass
from datetime import datetime
from uuid import UUID


@dataclass(frozen=True)
class OperatorDeviceAssignmentRecord:
	operator_id: UUID
	device_id: str
	assigned_at: datetime