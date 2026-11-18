from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status

from app.api.deps import require_permission
from app.models.audit_event import AuditEventRecord
from app.schemas.audit import AuditEventResponse
from app.services.audit_service import (
	AuditHistoryNotFoundError,
	get_command_audit_history,
)

router = APIRouter(prefix="/audit", tags=["audit"])


@router.get(
	"/{command_id}",
	response_model=list[AuditEventResponse],
	dependencies=[Depends(require_permission("audit:read"))],
)
def read_command_audit(command_id: UUID) -> list[AuditEventRecord]:
	try:
		return get_command_audit_history(command_id)
	except AuditHistoryNotFoundError as error:
		raise HTTPException(
			status_code=status.HTTP_404_NOT_FOUND,
			detail={"code": "AUDIT_HISTORY_NOT_FOUND", "message": str(error)},
		) from error