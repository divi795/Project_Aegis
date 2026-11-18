from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from app.schemas.device_state import TelemetryProvenance


@dataclass(frozen=True)
class TelemetryAuditEventRecord:
	event_id: UUID
	device_id: str
	provenance: TelemetryProvenance
	reporter_operator_id: UUID | None
	received_at: datetime
	device_timestamp: datetime