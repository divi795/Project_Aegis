from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.api.deps import require_permission
from app.models.audit_event import AuditEventRecord
from app.schemas.audit import AuditEventResponse
from app.services.audit_service import (
	AuditHistoryNotFoundError,
	get_command_audit_history,
	list_audit_events,
)

router = APIRouter(prefix="/audit", tags=["audit"])


@router.get(
	"",
	response_model=list[AuditEventResponse],
	dependencies=[Depends(require_permission("audit:read"))],
)
def read_recent_audit_events(
	command_id: UUID | None = Query(default=None),
	decision: str | None = Query(default=None),
	limit: int = Query(default=100, ge=1, le=500),
	offset: int = Query(default=0, ge=0),
) -> list[AuditEventRecord]:
	return list_audit_events(
		command_id=command_id,
		decision=decision,
		limit=limit,
		offset=offset,
	)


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
